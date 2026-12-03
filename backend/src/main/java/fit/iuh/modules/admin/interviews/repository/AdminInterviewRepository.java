package fit.iuh.modules.admin.interviews.repository;

import fit.iuh.modules.admin.interviews.model.InterviewStatus;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.*;

@Repository
@RequiredArgsConstructor
public class AdminInterviewRepository {
    private static final String CATALOG = """
            WITH catalog AS (
                SELECT s.id, u.username AS candidate_name, s.role_title, s.user_rating,
                       s.created_at, s.started_at, s.ended_at, s.status AS raw_status,
                       s.interaction_mode, read_interview_session_configuration(s.id) AS config_json,
                       s.termination_reason, s.weighted_readiness_percent,
                       CASE
                           WHEN s.status = 'COMPLETED' THEN 'COMPLETED'
                           WHEN s.status IN ('STOPPED_EARLY', 'CANCELLED') THEN 'ANOMALY'
                           WHEN s.status = 'IN_PROGRESS' AND s.ended_at IS NULL THEN 'IN_PROGRESS'
                           WHEN s.status = 'NOT_STARTED' AND s.ended_at IS NULL THEN 'NOT_STARTED'
                           ELSE 'OTHER'
                       END AS admin_status
                FROM interview_sessions s
                JOIN users u ON u.id = coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id))
                WHERE :search = '' OR strpos(lower(s.id::text), lower(:search)) > 0
                   OR strpos(lower(u.username), lower(:search)) > 0
                   OR strpos(lower(coalesce(s.role_title, '')), lower(:search)) > 0
            )
            """;
    private final NamedParameterJdbcTemplate jdbc;

    public Map<InterviewStatus, Long> counts(String search) {
        var counts = new EnumMap<InterviewStatus, Long>(InterviewStatus.class);
        jdbc.query(CATALOG + "SELECT admin_status, count(*) FROM catalog GROUP BY admin_status",
                new MapSqlParameterSource("search", search),
                (org.springframework.jdbc.core.RowCallbackHandler) row ->
                        counts.put(InterviewStatus.valueOf(row.getString(1)), row.getLong(2)));
        return counts;
    }

    public List<Row> page(String search, InterviewStatus status, long offset, int size) {
        var params = new MapSqlParameterSource("search", search).addValue("offset", offset).addValue("size", size);
        String where = "";
        if (status != null) {
            where = "WHERE admin_status = :status ";
            params.addValue("status", status.name());
        }
        return jdbc.query(CATALOG + "SELECT * FROM catalog " + where
                        + "ORDER BY created_at DESC, id DESC LIMIT :size OFFSET :offset", params,
                (row, index) -> row(row));
    }

    public Optional<DetailRow> detail(UUID id) {
        return jdbc.query(CATALOG + """
                SELECT c.*, cv.file_name AS cv_name, jd.title AS jd_title, p.company,
                       p.id AS profile_id,
                       p.analysis_matching_score AS matching_score,
                       (p.analysis_analyzed_at IS NOT NULL) AS has_gap,
                       read_relational_payload(s.public_payload_id)::text AS public_json,
                       read_interview_snapshot_member(s.id, ARRAY['policy']) AS policy_json
                FROM catalog c
                JOIN interview_sessions s ON s.id = c.id
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                LEFT JOIN resumes cv ON cv.id = coalesce(p.resume_id, s.resume_id)
                LEFT JOIN job_descriptions jd ON jd.id = coalesce(p.jd_id, s.jd_id)
                WHERE c.id = :id
                """, new MapSqlParameterSource("id", id).addValue("search", ""),
                (row, index) -> new DetailRow(row(row), row.getObject("profile_id", UUID.class),
                        row.getString("cv_name"), row.getString("jd_title"), row.getString("company"),
                        decimal(row, "matching_score"), row.getBoolean("has_gap"),
                        row.getString("public_json"), row.getString("policy_json")))
                .stream().findFirst();
    }

    public Optional<QualityRow> quality(UUID id) {
        return jdbc.query("""
                SELECT cv.raw_text AS cv,
                       jd.raw_text AS jd,
                       p.id AS profile_id,
                       NULL::text AS draft_skills_json,
                       s.interaction_mode, read_interview_session_configuration(s.id) AS config_json,
                       read_relational_payload(s.public_payload_id)::text AS public_json
                FROM interview_sessions s
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                LEFT JOIN resumes cv ON cv.id = coalesce(p.resume_id, s.resume_id)
                LEFT JOIN job_descriptions jd ON jd.id = coalesce(p.jd_id, s.jd_id)
                WHERE s.id = :id
                """, new MapSqlParameterSource("id", id), (row, index) -> new QualityRow(
                row.getString("cv"), row.getString("jd"), row.getObject("profile_id", UUID.class),
                row.getString("draft_skills_json"),
                row.getString("interaction_mode"), row.getString("config_json"), row.getString("public_json")))
                .stream().findFirst();
    }

    public Optional<DocumentsRow> documents(UUID id) {
        return jdbc.query("""
                SELECT cv.file_name AS cv_name, cv.raw_text AS cv_text, cv.file_url AS cv_file,
                       jd.title AS jd_title, jd.raw_text AS jd_text, jd.file_url AS jd_file
                FROM interview_sessions s
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                LEFT JOIN resumes cv ON cv.id = coalesce(p.resume_id, s.resume_id)
                LEFT JOIN job_descriptions jd ON jd.id = coalesce(p.jd_id, s.jd_id)
                WHERE s.id = :id
                """, new MapSqlParameterSource("id", id), (row, index) -> new DocumentsRow(
                new DocumentRow(row.getString("cv_name"), row.getString("cv_text"), row.getString("cv_file")),
                new DocumentRow(row.getString("jd_title"), row.getString("jd_text"), row.getString("jd_file"))))
                .stream().findFirst();
    }

    public Optional<MatchingRow> matching(UUID id) {
        return jdbc.query("""
                SELECT p.id AS profile_id,
                       NULL::text AS draft_skills,
                       p.analysis_matching_score AS matching_score,
                       coalesce(p.analysis_degraded, FALSE) AS degraded,
                       (p.analysis_analyzed_at IS NOT NULL) AS has_report
                FROM interview_sessions s
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                WHERE s.id = :id
                """, new MapSqlParameterSource("id", id),
                (row, index) -> new MatchingRow(row.getObject("profile_id", UUID.class),
                        row.getString("draft_skills"), decimal(row, "matching_score"),
                        row.getBoolean("degraded"), row.getBoolean("has_report"))).stream().findFirst();
    }

    private static Row row(ResultSet result) throws SQLException {
        return new Row(
                result.getObject("id", UUID.class).toString(),
                result.getString("candidate_name"),
                result.getString("role_title"),
                InterviewStatus.valueOf(result.getString("admin_status")),
                result.getString("raw_status"),
                result.getString("interaction_mode"),
                instant(result, "created_at"),
                instant(result, "started_at"),
                instant(result, "ended_at"),
                result.getObject("user_rating", Integer.class),
                result.getString("config_json"),
                result.getString("termination_reason"),
                result.getObject("weighted_readiness_percent", Integer.class)
        );
    }

    private static Instant instant(ResultSet result, String column) throws SQLException {
        OffsetDateTime value = result.getObject(column, OffsetDateTime.class);
        return value == null ? null : value.toInstant();
    }

    private static Double decimal(ResultSet result, String column) throws SQLException {
        var value = result.getBigDecimal(column);
        return value == null ? null : value.doubleValue();
    }

    public record Row(String id, String candidateName, String roleTitle, InterviewStatus status, String rawStatus,
                      String interactionMode, Instant createdAt, Instant startedAt, Instant endedAt,
                      Integer userRating, String configJson, String terminationReason, Integer readinessPercent) {}
    public record DetailRow(Row session, UUID profileId, String cvName, String jdTitle, String company, Double matchingScore,
                            boolean hasGap, String publicJson, String policyJson) {}
    public record QualityRow(String cv, String jd, UUID profileId, String draftSkillsJson,
                             String interactionMode, String configJson, String publicJson) {
        @Override public String toString() { return "QualityRow[redacted]"; }
    }
    public record DocumentsRow(DocumentRow cv, DocumentRow jd) {}
    public record DocumentRow(String name, String text, String locator) {
        @Override public String toString() { return "DocumentRow[redacted]"; }
    }
    public record MatchingRow(UUID profileId, String draftSkillsJson, Double matchingScore,
                              boolean degraded, boolean hasReport) {}
}
