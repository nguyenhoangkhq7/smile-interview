package fit.iuh.modules.admin.users.repository;

import fit.iuh.modules.admin.users.dto.AdminUserDtos.*;
import fit.iuh.modules.admin.users.model.UserCatalogFilter;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.session.entity.SessionStatus;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.PreparedStatementCallback;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Consumer;

@Repository
@RequiredArgsConstructor
public class AdminUserReadRepository {
    private static final String FILTER = """
            WHERE (CAST(:role AS text) IS NULL OR u.role = :role)
              AND (CAST(:locked AS boolean) IS NULL OR (u.locked_at IS NOT NULL) = :locked)
              AND (strpos(lower(u.username), :search) > 0 OR strpos(lower(u.email), :search) > 0
                   OR strpos(coalesce(u.phone_number, ''), :search) > 0)
            """;
    private static final String INTERVIEW_EXISTS = """
            AND (s.state_version > 0 OR s.status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
            """;
    private static final String SUMMARY = """
            SELECT u.id, u.username, u.email, u.phone_number, u.role, u.locked_at IS NOT NULL AS locked,
                   u.created_at, u.lock_reason, u.id = :actor AS self,
                   (SELECT count(*) FROM application_profiles p
                    WHERE application_profile_owner(p.id) = u.id AND p.deleted_at IS NULL AND p.status = 'ACTIVE') AS profiles,
                   (SELECT count(*) FROM interview_sessions s
                    WHERE coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id)) = u.id
            """ + INTERVIEW_EXISTS + ") AS interviews FROM users u ";
    private static final String ORDER = " ORDER BY u.created_at DESC, u.id DESC ";
    private static final RowMapper<Summary> SUMMARY_ROW = (rs, row) -> new Summary(
            rs.getObject("id", UUID.class), rs.getString("username"), rs.getString("email"),
            rs.getString("phone_number"), Role.valueOf(rs.getString("role")),
            rs.getBoolean("locked") ? Status.LOCKED : Status.ACTIVE, instant(rs, "created_at"),
            rs.getLong("profiles"), rs.getLong("interviews"), rs.getBoolean("self"), rs.getString("lock_reason"));

    private final NamedParameterJdbcTemplate jdbc;

    public Stats stats() {
        return jdbc.getJdbcTemplate().queryForObject("""
                SELECT count(*) AS total, count(*) FILTER (WHERE locked_at IS NULL) AS active,
                       count(*) FILTER (WHERE locked_at IS NOT NULL) AS locked,
                       count(*) FILTER (
                           WHERE created_at >= date_trunc('day', now(), 'Asia/Ho_Chi_Minh') - interval '29 days'
                       ) AS registered_recently
                FROM users u
                """, (rs, row) -> new Stats(rs.getLong("total"), rs.getLong("active"),
                rs.getLong("locked"), rs.getLong("registered_recently")));
    }

    public long count(UserCatalogFilter filter) {
        return jdbc.queryForObject("SELECT count(*) FROM users u " + FILTER, parameters(filter), Long.class);
    }

    public List<Summary> page(UserCatalogFilter filter, UUID actor, int page, int size) {
        var params = parameters(filter).addValue("actor", actor).addValue("size", size)
                .addValue("offset", (page - 1L) * size);
        return jdbc.query(SUMMARY + FILTER + ORDER + " LIMIT :size OFFSET :offset", params, SUMMARY_ROW);
    }

    public void export(UserCatalogFilter filter, UUID actor, Consumer<Summary> consume) {
        jdbc.execute(SUMMARY + FILTER + ORDER, parameters(filter).addValue("actor", actor),
                (PreparedStatementCallback<Void>) statement -> {
                    statement.setFetchSize(500);
                    try (var results = statement.executeQuery()) {
                        int index = 0;
                        while (results.next()) consume.accept(SUMMARY_ROW.mapRow(results, index++));
                    }
                    return null;
                });
    }

    public Optional<Summary> summary(UUID user, UUID actor) {
        return jdbc.query(SUMMARY + "WHERE u.id = :user",
                new MapSqlParameterSource("user", user).addValue("actor", actor), SUMMARY_ROW).stream().findFirst();
    }

    public List<Interview> recentInterviews(UUID user) {
        return jdbc.query("""
                SELECT id::text AS id, role_title, status, weighted_readiness_percent AS score,
                       coalesce(started_at, created_at) AS started_at, ended_at
                FROM interview_sessions s WHERE coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id)) = :user
                """ + INTERVIEW_EXISTS + " ORDER BY coalesce(started_at, created_at) DESC, id DESC LIMIT 10",
                new MapSqlParameterSource("user", user), (rs, row) -> new Interview(
                        rs.getString("id"),
                        rs.getString("role_title"),
                        SessionStatus.valueOf(rs.getString("status")).apiLabel(),
                        rs.getObject("score", Integer.class),
                        instant(rs, "started_at"),
                        instant(rs, "ended_at")));
    }

    public List<Profile> recentProfiles(UUID user) {
        return jdbc.query("""
                SELECT id, title, role_title, created_at FROM application_profiles
                WHERE application_profile_owner(id) = :user AND deleted_at IS NULL AND status = 'ACTIVE'
                ORDER BY created_at DESC, id DESC LIMIT 10
                """, new MapSqlParameterSource("user", user), (rs, row) -> new Profile(rs.getObject("id", UUID.class),
                rs.getString("title"), rs.getString("role_title"), instant(rs, "created_at")));
    }

    public List<Plan> activePlans(UUID user) {
        return jdbc.query("""
                SELECT p.id, p.title, count(t.id) AS total, count(t.id) FILTER (WHERE t.status = 'DONE') AS completed
                FROM study_plans p JOIN application_profiles a ON a.id = p.application_profile_id
                LEFT JOIN study_tasks t ON t.plan_id = p.id
                WHERE application_profile_owner(a.id) = :user AND a.deleted_at IS NULL AND a.status = 'ACTIVE' AND p.status = 'ACTIVE'
                GROUP BY p.id ORDER BY p.updated_at DESC, p.id DESC LIMIT 10
                """, new MapSqlParameterSource("user", user), (rs, row) ->
                new Plan(rs.getLong("id"), rs.getString("title"), rs.getLong("total"), rs.getLong("completed")));
    }

    private static Instant instant(ResultSet rs, String column) throws SQLException {
        OffsetDateTime value = rs.getObject(column, OffsetDateTime.class);
        return value == null ? null : value.toInstant();
    }

    private static MapSqlParameterSource parameters(UserCatalogFilter filter) {
        return new MapSqlParameterSource("search", filter.search())
                .addValue("role", filter.role() == null ? null : filter.role().name(), java.sql.Types.VARCHAR)
                .addValue("locked", filter.status() == null ? null : filter.status() == Status.LOCKED, java.sql.Types.BOOLEAN);
    }
}
