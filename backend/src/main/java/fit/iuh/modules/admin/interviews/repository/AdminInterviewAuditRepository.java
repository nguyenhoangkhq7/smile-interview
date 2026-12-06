package fit.iuh.modules.admin.interviews.repository;

import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.RuntimeModels;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest.Sampling;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.*;

@Repository
@RequiredArgsConstructor
public class AdminInterviewAuditRepository {
    private static final String ADMIN_STATUS = """
            CASE
                WHEN s.status = 'COMPLETED' THEN 'COMPLETED'
                WHEN s.status IN ('STOPPED_EARLY', 'CANCELLED') THEN 'ANOMALY'
                WHEN s.status = 'IN_PROGRESS' AND s.ended_at IS NULL THEN 'IN_PROGRESS'
                WHEN s.status = 'NOT_STARTED' AND s.ended_at IS NULL THEN 'NOT_STARTED'
                ELSE 'OTHER'
            END
            """;

    private static final String AUDIT_MODE = """
            coalesce(s.interaction_mode,
                CASE upper(btrim(config.payload->>'interaction_mode'))
                    WHEN 'VOICE' THEN 'VOICE'
                    WHEN 'TEXT' THEN 'TEXT'
                END)
            """;

    private final NamedParameterJdbcTemplate jdbc;

    public List<UUID> selectSessionIds(InterviewAuditRequest request) {
        if (request.id() != null) {
            return jdbc.query("SELECT id FROM interview_sessions WHERE id = :id",
                    new MapSqlParameterSource("id", request.id()),
                    (rs, i) -> rs.getObject("id", UUID.class));
        }

        var params = sessionParams(request);
        var where = new StringBuilder("WHERE 1 = 1\n");
        where.append("  AND (CAST(:from AS timestamptz) IS NULL OR s.created_at >= :from)\n");
        where.append("  AND (CAST(:to AS timestamptz) IS NULL OR s.created_at < :to)\n");
        where.append("  AND (CAST(:status AS text) IS NULL OR (").append(ADMIN_STATUS).append(") = :status)\n");
        where.append("  AND (CAST(:rawStatus AS text) IS NULL OR s.status = :rawStatus)\n");
        where.append("  AND (CAST(:mode AS text) IS NULL OR (").append(AUDIT_MODE).append(") = :mode)\n");
        where.append("  AND (CAST(:purpose AS text) IS NULL OR s.session_purpose = :purpose)\n");
        where.append("  AND (CAST(:focusedMode AS text) IS NULL OR coalesce(s.focused_question_mode, config.payload->>'focused_question_mode') = :focusedMode)\n");
        where.append("  AND (:search = '' OR strpos(lower(s.id::text), lower(:search)) > 0 OR strpos(lower(coalesce(s.role_title, '')), lower(:search)) > 0)\n");
        where.append("  AND (NOT :degradedOnly OR p.analysis_degraded IS TRUE)\n");

        if (request.nonCompleteOnly()) {
            where.append("""
                      AND s.status IN ('COMPLETED', 'STOPPED_EARLY', 'CANCELLED')
                      AND coalesce(s.termination_reason, read_relational_payload(s.public_payload_id)#>>'{report,termination_reason}')
                          IS DISTINCT FROM 'PLAN_COMPLETE'
                    """);
        }
        if (request.hasCodingOnly()) {
            where.append("""
                      AND (s.focused_question_mode = 'CODING'
                           OR EXISTS (SELECT 1 FROM interview_turns t
                                      WHERE t.session_id = s.id AND (t.question_mode = 'CODING' OR t.submitted_code IS NOT NULL)))
                    """);
        }
        if (request.hasClarificationOnly()) {
            where.append("""
                      AND s.public_payload_id IS NOT NULL
                      AND EXISTS (
                          SELECT 1 FROM jsonb_array_elements(
                              CASE WHEN jsonb_typeof(read_relational_payload(s.public_payload_id)->'turns') = 'array'
                                   THEN read_relational_payload(s.public_payload_id)->'turns' ELSE '[]'::jsonb END
                          ) t
                          WHERE jsonb_typeof(t->'clarifications') = 'array' AND jsonb_array_length(t->'clarifications') > 0
                      )
                    """);
        }
        if (!"NOT_STARTED".equals(request.rawStatus()) && request.status() != fit.iuh.modules.admin.interviews.model.InterviewStatus.NOT_STARTED) {
            where.append("""
                      AND (
                          EXISTS (
                              SELECT 1 FROM interview_turns t
                              WHERE t.session_id = s.id AND (NOT :excludePending OR t.is_pending = FALSE)
                          )
                          OR (
                              NOT EXISTS (SELECT 1 FROM interview_turns t WHERE t.session_id = s.id)
                              AND s.public_payload_id IS NOT NULL
                              AND (
                                  jsonb_array_length(
                                      CASE WHEN jsonb_typeof(read_relational_payload(s.public_payload_id)->'turns') = 'array'
                                           THEN read_relational_payload(s.public_payload_id)->'turns' ELSE '[]'::jsonb END
                                  ) > 0
                                  OR (NOT :excludePending AND jsonb_typeof(read_relational_payload(s.public_payload_id)#>'{pending_turn,turn_id}') = 'string')
                              )
                          )
                      )
                    """);
            params.addValue("excludePending", request.excludePendingTurns());
        }

        String orderBy = request.sampling() == Sampling.RANDOM
                ? "ORDER BY random() LIMIT :limit"
                : "ORDER BY s.created_at DESC, s.id DESC LIMIT :limit";

        String sql = """
                SELECT s.id
                FROM interview_sessions s
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                LEFT JOIN interview_configuration_payloads config ON config.session_id = s.id
                """ + where + orderBy;
        return jdbc.query(sql, params, (rs, i) -> rs.getObject("id", UUID.class));
    }

    public List<UUID> selectProfileIds(InterviewAuditRequest request) {
        var params = new MapSqlParameterSource()
                .addValue("from", request.fromInclusive())
                .addValue("to", request.toExclusive())
                .addValue("profileStatus", request.profileStatus())
                .addValue("search", request.search())
                .addValue("degradedOnly", request.degradedOnly())
                .addValue("limit", request.limit());

        String orderBy = request.sampling() == Sampling.RANDOM
                ? "ORDER BY random() LIMIT :limit"
                : "ORDER BY p.analysis_analyzed_at DESC, p.id DESC LIMIT :limit";

        String sql = """
                SELECT p.id
                FROM application_profiles p
                WHERE p.analysis_analyzed_at IS NOT NULL
                  AND p.deleted_at IS NULL
                  AND EXISTS (SELECT 1 FROM profile_skills ps WHERE ps.application_profile_id = p.id)
                  AND (CAST(:from AS timestamptz) IS NULL OR p.analysis_analyzed_at >= :from)
                  AND (CAST(:to AS timestamptz) IS NULL OR p.analysis_analyzed_at < :to)
                  AND (CAST(:profileStatus AS text) IS NULL OR p.status = :profileStatus)
                  AND (:search = '' OR strpos(lower(p.id::text), lower(:search)) > 0
                       OR strpos(lower(coalesce(p.role_title, '')), lower(:search)) > 0
                       OR strpos(lower(coalesce(p.title, '')), lower(:search)) > 0
                       OR strpos(lower(coalesce(p.company, '')), lower(:search)) > 0)
                  AND (NOT :degradedOnly OR p.analysis_degraded IS TRUE)
                """ + orderBy;
        return jdbc.query(sql, params, (rs, i) -> rs.getObject("id", UUID.class));
    }

    public List<UUID> findSessionIdsForProfiles(Collection<UUID> profileIds) {
        if (profileIds == null || profileIds.isEmpty()) return List.of();
        return jdbc.query("""
                SELECT s.id
                FROM interview_sessions s
                WHERE s.application_profile_id IN (:ids)
                  AND (
                      EXISTS (SELECT 1 FROM interview_turns t WHERE t.session_id = s.id)
                      OR s.public_payload_id IS NOT NULL
                  )
                ORDER BY s.created_at DESC, s.id DESC
                """, new MapSqlParameterSource("ids", profileIds), (rs, i) -> rs.getObject("id", UUID.class));
    }

    public List<ProfileRow> loadProfiles(Collection<UUID> profileIds, boolean includeDocuments) {
        if (profileIds == null || profileIds.isEmpty()) return List.of();
        String docCols = includeDocuments
                ? "cv.raw_text AS cv_text, jd.raw_text AS jd_text"
                : "NULL::text AS cv_text, NULL::text AS jd_text";
        String sql = """
                SELECT p.id, p.status, p.title, p.company, p.role_title, p.created_at, p.analysis_analyzed_at,
                       p.analysis_runtime_revision, p.analysis_degraded, p.analysis_scoring_method,
                       p.analysis_matching_score, p.analysis_scoring_weight_total,
                       p.analysis_scoring_weighted_coverage, p.analysis_eligibility_state,
                       u.id AS user_id, u.username,
                       cv.file_name AS cv_filename, jd.title AS jd_title,
                       %s
                FROM application_profiles p
                JOIN users u ON u.id = application_profile_owner(p.id)
                LEFT JOIN resumes cv ON cv.id = p.resume_id
                LEFT JOIN job_descriptions jd ON jd.id = p.jd_id
                WHERE p.id IN (:ids)
                ORDER BY coalesce(p.analysis_analyzed_at, p.created_at) DESC, p.id DESC
                """.formatted(docCols);
        return jdbc.query(sql, new MapSqlParameterSource("ids", profileIds), (rs, i) -> new ProfileRow(
                rs.getObject("id", UUID.class),
                rs.getString("status"),
                rs.getObject("user_id", UUID.class),
                rs.getString("username"),
                rs.getString("role_title"),
                rs.getString("company"),
                instant(rs, "created_at"),
                instant(rs, "analysis_analyzed_at"),
                rs.getObject("analysis_runtime_revision", Long.class),
                rs.getObject("analysis_degraded", Boolean.class),
                rs.getString("analysis_scoring_method"),
                rs.getBigDecimal("analysis_matching_score"),
                rs.getBigDecimal("analysis_scoring_weight_total"),
                rs.getBigDecimal("analysis_scoring_weighted_coverage"),
                rs.getString("analysis_eligibility_state"),
                rs.getString("cv_filename"),
                rs.getString("jd_title"),
                rs.getString("cv_text"),
                rs.getString("jd_text")
        ));
    }

    public List<SessionRow> loadSessions(Collection<UUID> sessionIds, boolean includeDocuments) {
        if (sessionIds == null || sessionIds.isEmpty()) return List.of();
        String docCols = includeDocuments
                ? "cv.raw_text AS cv_text, jd.raw_text AS jd_text"
                : "NULL::text AS cv_text, NULL::text AS jd_text";
        String docJoins = includeDocuments ? """
                LEFT JOIN resumes cv ON cv.id = coalesce(p.resume_id, s.resume_id)
                LEFT JOIN job_descriptions jd ON jd.id = coalesce(p.jd_id, s.jd_id)
                """ : "";
        String sql = """
                SELECT s.id, s.application_profile_id, s.attempt_number, u.id AS user_id, u.username,
                       s.role_title, p.company, s.status AS raw_status, %s AS admin_status,
                       s.termination_reason, s.session_purpose, %s AS interaction_mode,
                       s.focused_question_mode, s.blueprint_revision,
                       s.created_at, s.started_at, s.ended_at,
                       s.weighted_readiness_percent,
                       p.analysis_runtime_revision, p.analysis_degraded, p.analysis_matching_score,
                       p.analysis_eligibility_state, p.analysis_scoring_method,
                       read_interview_session_configuration(s.id) AS config_json,
                       read_relational_payload(s.public_payload_id)::text AS public_json,
                       read_interview_snapshot(s.id) AS snapshot_json,
                       (CASE WHEN s.blueprint_revision IS NULL THEN read_profile_blueprint(p.id)
                             ELSE read_profile_blueprint_revision(p.id, s.blueprint_revision) END)::text AS blueprint_json,
                       %s
                FROM interview_sessions s
                LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                LEFT JOIN interview_configuration_payloads config ON config.session_id = s.id
                JOIN users u ON u.id = coalesce(s.standalone_user_id, application_profile_owner(p.id))
                %s
                WHERE s.id IN (:ids)
                ORDER BY s.created_at DESC, s.id DESC
                """.formatted(ADMIN_STATUS, AUDIT_MODE, docCols, docJoins);
        return jdbc.query(sql, new MapSqlParameterSource("ids", sessionIds), (rs, i) -> new SessionRow(
                rs.getObject("id", UUID.class),
                rs.getObject("application_profile_id", UUID.class),
                rs.getObject("attempt_number", Integer.class),
                rs.getObject("user_id", UUID.class),
                rs.getString("username"),
                rs.getString("role_title"),
                rs.getString("company"),
                rs.getString("raw_status"),
                rs.getString("admin_status"),
                rs.getString("termination_reason"),
                rs.getString("session_purpose"),
                rs.getString("interaction_mode"),
                rs.getString("focused_question_mode"),
                rs.getObject("blueprint_revision", Integer.class),
                instant(rs, "created_at"),
                instant(rs, "started_at"),
                instant(rs, "ended_at"),
                rs.getObject("weighted_readiness_percent", Integer.class),
                rs.getObject("analysis_runtime_revision", Long.class),
                rs.getObject("analysis_degraded", Boolean.class),
                rs.getBigDecimal("analysis_matching_score"),
                rs.getString("analysis_eligibility_state"),
                rs.getString("analysis_scoring_method"),
                rs.getString("config_json"),
                rs.getString("public_json"),
                rs.getString("snapshot_json"),
                rs.getString("blueprint_json"),
                rs.getString("cv_text"),
                rs.getString("jd_text")
        ));
    }

    public PreviewCounts countPreview(Collection<UUID> profileIds, Collection<UUID> sessionIds, boolean excludePending) {
        long skillCount = 0;
        long taskCount = 0;
        long eligibilityCount = 0;
        long turnCount = 0;
        long inProgressCount = 0;

        if (profileIds != null && !profileIds.isEmpty()) {
            var p = new MapSqlParameterSource("ids", profileIds);
            skillCount = queryLong("SELECT count(*) FROM profile_skills WHERE application_profile_id IN (:ids)", p);
            taskCount = queryLong("""
                    SELECT count(*) FROM profile_skill_tasks t
                    JOIN profile_skills s ON s.id = t.profile_skill_id
                    WHERE s.application_profile_id IN (:ids)
                    """, p);
            eligibilityCount = queryLong(
                    "SELECT count(*) FROM profile_eligibility_conditions WHERE application_profile_id IN (:ids)", p)
                    + queryLong("SELECT count(*) FROM profile_source_checks WHERE application_profile_id IN (:ids)", p);
        }

        if (sessionIds != null && !sessionIds.isEmpty()) {
            var s = new MapSqlParameterSource("ids", sessionIds).addValue("excludePending", excludePending);
            turnCount = queryLong("""
                    SELECT count(*) FROM interview_turns
                    WHERE session_id IN (:ids) AND (NOT :excludePending OR is_pending = FALSE)
                    """, s);
            if (turnCount == 0) {
                // Fallback for sessions whose turns exist only in payload (e.g., synthetic fixtures).
                turnCount = queryLong("""
                        SELECT coalesce(sum(
                            CASE WHEN jsonb_typeof(read_relational_payload(public_payload_id)->'turns') = 'array'
                                 THEN jsonb_array_length(read_relational_payload(public_payload_id)->'turns') ELSE 0 END
                        ), 0)
                        FROM interview_sessions
                        WHERE id IN (:ids) AND public_payload_id IS NOT NULL
                        """, s);
            }
            inProgressCount = queryLong(
                    "SELECT count(*) FROM interview_sessions WHERE id IN (:ids) AND status = 'IN_PROGRESS'", s);
        }

        return new PreviewCounts(skillCount, taskCount, eligibilityCount, turnCount, inProgressCount);
    }

    public List<UUID> profileIdsForSessions(Collection<UUID> sessionIds) {
        if (sessionIds == null || sessionIds.isEmpty()) return List.of();
        return jdbc.query("""
                SELECT DISTINCT application_profile_id
                FROM interview_sessions
                WHERE id IN (:ids) AND application_profile_id IS NOT NULL
                """, new MapSqlParameterSource("ids", sessionIds),
                (rs, i) -> rs.getObject("application_profile_id", UUID.class));
    }

    public RuntimeModels activeRuntimeModels() {
        var rows = jdbc.query("""
                SELECT revision, interview_model, fast_model, matching_model,
                       verifier_model, skill_gap_model, embedding_model
                FROM ai_runtime_configuration
                WHERE id = 1
                """, (rs, i) -> new RuntimeModels(
                rs.getObject("revision", Long.class),
                rs.getString("interview_model"),
                rs.getString("fast_model"),
                rs.getString("matching_model"),
                rs.getString("verifier_model"),
                rs.getString("skill_gap_model"),
                rs.getString("embedding_model")
        ));
        return rows.isEmpty() ? new RuntimeModels(null, null, null, null, null, null, null) : rows.getFirst();
    }

    private long queryLong(String sql, MapSqlParameterSource params) {
        Long value = jdbc.queryForObject(sql, params, Long.class);
        return value == null ? 0L : value;
    }

    private static MapSqlParameterSource sessionParams(InterviewAuditRequest request) {
        return new MapSqlParameterSource()
                .addValue("from", request.fromInclusive())
                .addValue("to", request.toExclusive())
                .addValue("status", request.status() == null ? null : request.status().name())
                .addValue("rawStatus", request.rawStatus())
                .addValue("mode", request.mode() == null ? null : request.mode().name())
                .addValue("purpose", request.purpose() == null ? null : request.purpose().name())
                .addValue("focusedMode", request.focusedMode())
                .addValue("search", request.search())
                .addValue("degradedOnly", request.degradedOnly())
                .addValue("limit", request.limit());
    }

    private static Instant instant(ResultSet rs, String column) throws SQLException {
        OffsetDateTime value = rs.getObject(column, OffsetDateTime.class);
        return value == null ? null : value.toInstant();
    }

    public record PreviewCounts(long skillCount, long taskCount, long eligibilityCount,
                                long turnCount, long inProgressCount) {}

    public record ProfileRow(
            UUID id, String status, UUID userId, String candidateName, String roleTitle, String company,
            Instant createdAt, Instant analyzedAt, Long runtimeRevision, Boolean degraded,
            String scoringMethod, BigDecimal matchingScore, BigDecimal scoringWeightTotal,
            BigDecimal scoringWeightedCoverage, String eligibilityState,
            String cvFilename, String jdTitle, String cvText, String jdText) {
        @Override public String toString() { return "ProfileRow[" + id + "]"; }
    }

    public record SessionRow(
            UUID id, UUID profileId, Integer attemptNumber, UUID userId, String candidateName,
            String roleTitle, String company, String rawStatus, String adminStatus,
            String terminationReason, String sessionPurpose, String interactionMode,
            String focusedMode, Integer blueprintRevision,
            Instant createdAt, Instant startedAt, Instant endedAt,
            Integer readinessPercent,
            Long analysisRuntimeRevision, Boolean analysisDegraded, BigDecimal matchingScore,
            String eligibilityState, String scoringMethod,
            String configJson, String publicJson, String snapshotJson, String blueprintJson,
            String cvText, String jdText) {
        @Override public String toString() { return "SessionRow[" + id + "]"; }
    }
}
