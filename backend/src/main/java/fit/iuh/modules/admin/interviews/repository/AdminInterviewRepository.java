package fit.iuh.modules.admin.interviews.repository;

import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.model.InterviewStatus;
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
public class AdminInterviewRepository {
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
                CASE WHEN config.payload IS NOT NULL
                     THEN coalesce(config.payload->>'interaction_mode', 'TEXT') END)
            """;
    private static final String CATALOG = """
            WITH catalog AS (
                SELECT s.id, u.username AS candidate_name, s.role_title, s.user_rating,
                       s.created_at, s.started_at, s.ended_at, s.status AS raw_status,
                       s.interaction_mode, read_interview_session_configuration(s.id) AS config_json,
                       s.termination_reason, s.weighted_readiness_percent,
                       %s AS admin_status
                FROM interview_sessions s
                JOIN users u ON u.id = coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id))
                WHERE :search = '' OR strpos(lower(s.id::text), lower(:search)) > 0
                   OR strpos(lower(u.username), lower(:search)) > 0
                   OR strpos(lower(coalesce(s.role_title, '')), lower(:search)) > 0
            )
            """.formatted(ADMIN_STATUS);
    private static final String AUDIT_BATCH = """
            WHERE (CAST(:from AS timestamptz) IS NULL OR s.created_at >= :from)
              AND (CAST(:to AS timestamptz) IS NULL OR s.created_at < :to)
              AND (CAST(:status AS text) IS NULL OR (%s) = :status)
              AND (CAST(:mode AS text) IS NULL OR (%s) = :mode)
              AND (:search = '' OR strpos(lower(s.id::text), lower(:search)) > 0
                   OR strpos(lower(coalesce(s.role_title, '')), lower(:search)) > 0)
              AND (NOT :degradedOnly OR p.analysis_degraded IS TRUE)
              AND (NOT :nonCompleteOnly OR (s.status IN ('COMPLETED', 'STOPPED_EARLY', 'CANCELLED')
                   AND coalesce(s.termination_reason, read_relational_payload(s.public_payload_id)#>>'{report,termination_reason}')
                           IS DISTINCT FROM 'PLAN_COMPLETE'))
              AND (CAST(:maxRating AS integer) IS NULL OR s.user_rating <= :maxRating)
            ORDER BY s.created_at DESC, s.id DESC LIMIT :limit
            """.formatted(ADMIN_STATUS, AUDIT_MODE);
    private static final String AUDIT_TURN_COUNT = """
            SELECT selected.id, submitted.count + CASE WHEN
                      jsonb_typeof(state.data#>'{pending_turn,turn_id}') = 'string'
                      AND state.data#>>'{pending_turn,turn_id}' <> ''
                      AND NOT coalesce(submitted.has_pending, FALSE)
                  THEN 1 ELSE 0 END AS row_count
            FROM selected
            CROSS JOIN LATERAL (
                SELECT read_relational_payload(selected.public_payload_id) AS data OFFSET 0
            ) state
            CROSS JOIN LATERAL (
                SELECT count(*), bool_or(turn->>'turn_id' = state.data#>>'{pending_turn,turn_id}') AS has_pending
                FROM jsonb_array_elements(CASE WHEN jsonb_typeof(state.data->'turns') = 'array'
                    THEN state.data->'turns' ELSE '[]'::jsonb END) AS turns(turn)
                WHERE jsonb_typeof(turn->'turn_id') = 'string' AND turn->>'turn_id' <> ''
            ) submitted
            """;
    private static final String AUDIT_ANALYSIS_COUNT = """
            SELECT selected.id, (SELECT count(*) FROM profile_skills
                                 WHERE application_profile_id = selected.application_profile_id) AS row_count
            FROM selected
            """;
    private static final String AUDIT_DATA = """
            SELECT s.id, s.application_profile_id, u.id AS user_id, u.username, s.role_title,
                   %s AS session_status, s.termination_reason, s.created_at, s.user_rating,
                   s.weighted_readiness_percent, s.focused_question_mode, %s AS interaction_mode,
                   p.analysis_runtime_revision, p.analysis_degraded, p.analysis_matching_score,
                   p.analysis_eligibility_state, %s
            FROM interview_sessions s
            LEFT JOIN application_profiles p ON p.id = s.application_profile_id
            LEFT JOIN interview_configuration_payloads config ON config.session_id = s.id
            JOIN users u ON u.id = coalesce(s.standalone_user_id, application_profile_owner(p.id))
            %s
            WHERE s.id IN (:ids)
            ORDER BY s.created_at DESC, s.id DESC
            """;
    private static final String AUDIT_PUBLIC_TURNS = """
            read_interview_session_configuration(s.id) AS config_json,
            read_relational_payload(s.public_payload_id)::text AS public_json,
            (CASE WHEN s.blueprint_revision IS NULL THEN read_profile_blueprint(p.id)
                  ELSE read_profile_blueprint_revision(p.id, s.blueprint_revision) END)::text AS blueprint_json
            """;
    private static final String AUDIT_NO_TURNS = "NULL AS config_json, NULL AS public_json, NULL AS blueprint_json";
    private static final String AUDIT_DOCUMENTS = """
            LEFT JOIN resumes cv ON cv.id = coalesce(p.resume_id, s.resume_id)
            LEFT JOIN job_descriptions jd ON jd.id = coalesce(p.jd_id, s.jd_id)
            """;
    private final NamedParameterJdbcTemplate jdbc;

    public List<AuditSelection> selectAuditSessions(InterviewAuditRequest request) {
        String filter = request.id() == null ? AUDIT_BATCH : "WHERE s.id = :id";
        String counts = request.dataset() == InterviewAuditRequest.Dataset.TURNS ? AUDIT_TURN_COUNT : AUDIT_ANALYSIS_COUNT;
        String sql = """
                WITH selected AS MATERIALIZED (
                    SELECT s.id, s.application_profile_id, s.public_payload_id
                    FROM interview_sessions s
                    LEFT JOIN application_profiles p ON p.id = s.application_profile_id
                    LEFT JOIN interview_configuration_payloads config ON config.session_id = s.id
                    %s
                )
                """.formatted(filter) + counts;
        return jdbc.query(sql, auditParams(request), (row, index) ->
                new AuditSelection(row.getObject("id", UUID.class), row.getLong("row_count")));
    }

    private static MapSqlParameterSource auditParams(InterviewAuditRequest request) {
        if (request.id() != null) return new MapSqlParameterSource("id", request.id());
        return new MapSqlParameterSource().addValue("from", request.fromInclusive())
                .addValue("to", request.toExclusive()).addValue("search", request.search())
                .addValue("status", request.status() == null ? null : request.status().name())
                .addValue("mode", request.mode() == null ? null : request.mode().name())
                .addValue("degradedOnly", request.degradedOnly()).addValue("nonCompleteOnly", request.nonCompleteOnly())
                .addValue("maxRating", request.maxRating()).addValue("limit", request.limit());
    }

    public List<AuditRow> auditRows(List<UUID> ids, InterviewAuditRequest request) {
        if (ids.isEmpty()) return List.of();
        String payloads = request.dataset() == InterviewAuditRequest.Dataset.TURNS ? AUDIT_PUBLIC_TURNS : AUDIT_NO_TURNS;
        String excerpts = request.includeDocuments() ? "cv.raw_text AS cv_text, jd.raw_text AS jd_text"
                : "NULL AS cv_text, NULL AS jd_text";
        String sql = AUDIT_DATA.formatted(ADMIN_STATUS, AUDIT_MODE, payloads + ", " + excerpts,
                request.includeDocuments() ? AUDIT_DOCUMENTS : "");
        return jdbc.query(sql, new MapSqlParameterSource("ids", ids), (row, index) -> auditRow(row));
    }

    private static AuditRow auditRow(ResultSet row) throws SQLException {
        var session = new AuditSession(row.getObject("id", UUID.class), row.getObject("application_profile_id", UUID.class),
                row.getObject("user_id", UUID.class), row.getString("username"), row.getString("role_title"),
                row.getString("session_status"), row.getString("termination_reason"), row.getString("interaction_mode"),
                instant(row, "created_at"), row.getObject("weighted_readiness_percent", Integer.class),
                row.getObject("user_rating", Integer.class), row.getString("focused_question_mode"));
        var analysis = new AuditAnalysis(row.getObject("analysis_runtime_revision", Long.class),
                row.getObject("analysis_degraded", Boolean.class), row.getBigDecimal("analysis_matching_score"),
                row.getString("analysis_eligibility_state"));
        return new AuditRow(session, analysis, row.getString("config_json"), row.getString("public_json"),
                row.getString("blueprint_json"), row.getString("cv_text"), row.getString("jd_text"));
    }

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
    public record AuditSelection(UUID id, long rowCount) {}
    public record AuditSession(UUID id, UUID profileId, UUID userId, String candidateName, String roleTitle,
                               String status, String terminationReason, String mode, Instant createdAt,
                               Integer readinessPercent, Integer userRating, String focusedMode) {
        @Override public String toString() { return "AuditSession[" + id + "]"; }
    }
    public record AuditAnalysis(Long runtimeRevision, Boolean degraded, BigDecimal matchingScore,
                                String eligibilityState) {}
    public record AuditRow(AuditSession session, AuditAnalysis analysis, String configJson, String publicJson,
                           String blueprintJson, String cvText, String jdText) {
        @Override public String toString() { return "AuditRow[" + session.id() + "]"; }
    }
}
