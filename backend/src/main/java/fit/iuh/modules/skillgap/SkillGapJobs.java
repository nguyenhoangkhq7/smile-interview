package fit.iuh.modules.skillgap;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyConfigService;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.AnalyzeWithReportResponseDto;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Phase;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Progress;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.HexFormat;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class SkillGapJobs {
    public static final int MAX_ATTEMPTS = 3;
    public static final long SUBMISSION_LOCK = 68412705L;

    enum Failure { PROCESSING_FAILED, UPSTREAM, TIMEOUT }
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final AiPolicyConfigService aiPolicy;
    private final ProfileRubricSyncService rubricSync;

    @Value("${app.skill-gap.pipeline-version:2}")
    private String pipelineVersion;

    record Input(String cv, String jd, UUID profileId, String skills, String report,
                 String cachedKey, long cachedRevision, boolean fixed) {}
    public record Status(UUID job_id, String status, JsonNode result, Phase phase, String step) {}
    public record Submission(JsonNode cached, Status job) {}
    record Claim(UUID id, UUID session, UUID owner, String key, int attempt, UUID token, long runtimeRevision) {}

    private Input input(UUID session, UUID owner) {
        return db.query("""
            SELECT coalesce(r.raw_text, '') AS cv,
                   coalesce(d.raw_text, '') AS jd,
                   p.id AS profile_id,
                   sa.skill_gap_json::text AS draft_skills,
                   coalesce(p.gap_report_json::text, sa.gap_report_json::text) AS report,
                   sa.input_key AS cached_key,
                   coalesce(sa.runtime_revision, 0) AS cached_revision,
                   p.id IS NOT NULL AS fixed
            FROM interview_sessions s
            LEFT JOIN application_profiles p ON p.id = s.application_profile_id
            LEFT JOIN resumes r ON r.id = coalesce(p.resume_id, s.resume_id)
            LEFT JOIN job_descriptions d ON d.id = coalesce(p.jd_id, s.jd_id)
            LEFT JOIN session_analyses sa ON sa.session_id = s.id
            WHERE s.id = ? AND s.user_id = ? FOR UPDATE OF s
            """, (rs, n) -> {
                UUID profileId = rs.getObject("profile_id", UUID.class);
                String skillsJson = profileId != null
                        ? rubricSync.reconstructSkillsNode(profileId).toString()
                        : rs.getString("draft_skills");
                return new Input(
                        rs.getString("cv"),
                        rs.getString("jd"),
                        profileId,
                        skillsJson,
                        rs.getString("report"),
                        rs.getString("cached_key"),
                        rs.getLong("cached_revision"),
                        rs.getBoolean("fixed")
                );
            }, session, owner)
                .stream().findFirst().orElseThrow(() -> new ResourceNotFoundException("Session not found"));
    }

    private String key(Input input) {
        try {
            byte[] bytes = json.writeValueAsBytes(List.of(pipelineVersion, input.cv(), input.jd()));
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        } catch (NoSuchAlgorithmException | JsonProcessingException ex) {
            throw new IllegalStateException("Cannot identify analysis inputs", ex);
        }
    }

    @Transactional
    public Submission submit(UUID session, UUID owner, boolean refresh) throws JsonProcessingException {
        db.query("SELECT pg_advisory_xact_lock_shared(?)", (ResultSet row) -> {}, SUBMISSION_LOCK);
        Input in = input(session, owner);
        if (refresh && in.fixed()) throw new ResponseStatusException(HttpStatus.CONFLICT, "Profile analysis is fixed");
        long revision = aiPolicy.revision();
        String key = key(in);
        var existing = db.query("""
            SELECT id, status, result_json::text AS result_json, phase, step FROM skill_gap_jobs
            WHERE session_id = ? AND owner_id = ? AND input_key = ? AND status IN ('PENDING', 'RUNNING')
            """, this::statusRow, session, owner, key);
        if (!existing.isEmpty()) return new Submission(null, existing.getFirst());
        if (!refresh && in.skills() != null && in.report() != null &&
                (in.fixed() || revision == in.cachedRevision() && (in.cachedKey() == null || key.equals(in.cachedKey())))) {
            var cached = json.createObjectNode().put("analysis_id", session.toString());
            try {
                cached.set("skills", json.readTree(in.skills()));
                cached.set("report", json.readTree(in.report()));
                if (cached.path("skills").isArray() && cached.path("report").isObject())
                    return new Submission(cached, null);
            } catch (JsonProcessingException ex) {
                if (in.fixed()) throw ex;
            }
        }
        if (in.fixed()) throw new IllegalStateException("Invalid fixed profile analysis");
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO skill_gap_jobs(id, session_id, owner_id, input_key, status) VALUES (?, ?, ?, ?, 'PENDING')",
                id, session, owner, key);
        return new Submission(null, new Status(id, "PENDING", null, null, null));
    }

    public Status status(UUID session, UUID owner, UUID job) {
        return db.query("""
            SELECT j.id, j.status, j.result_json::text AS result_json, j.phase, j.step
            FROM skill_gap_jobs j JOIN interview_sessions s ON s.id = j.session_id
            WHERE j.id = ? AND j.session_id = ? AND j.owner_id = ? AND s.user_id = ?
            """, this::statusRow, job, session, owner, owner).stream().findFirst()
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found"));
    }

    private Status statusRow(ResultSet rs, int row) throws SQLException {
        String result = rs.getString("result_json");
        String status = rs.getString("status");
        String phase = "RUNNING".equals(status) ? rs.getString("phase") : null;
        try {
            return new Status(rs.getObject("id", UUID.class), status,
                    result == null ? null : json.readTree(result), phase == null ? null : Phase.valueOf(phase),
                    phase == null ? null : rs.getString("step"));
        } catch (JsonProcessingException ex) { throw new SQLException("Invalid stored analysis", ex); }
    }

    @Transactional
    public Claim claim(int leaseSeconds) {
        db.update("""
            UPDATE skill_gap_jobs SET status = 'FAILED', lease_until = NULL, claim_token = NULL,
                finished_at = clock_timestamp(), failure_code = 'LEASE_EXPIRED'
            WHERE status = 'RUNNING' AND lease_until <= clock_timestamp() AND attempts >= ?
            """, MAX_ATTEMPTS);
        return db.query("""
            WITH candidate AS (
                SELECT id FROM skill_gap_jobs
                WHERE (status = 'PENDING' AND available_at <= clock_timestamp()) OR
                      (status = 'RUNNING' AND lease_until <= clock_timestamp() AND attempts < ?)
                ORDER BY priority_at NULLS LAST, available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE skill_gap_jobs j SET status = 'RUNNING', attempts = attempts + 1, priority_at = NULL, phase = NULL, step = NULL,
                claim_token = ?, claimed_at = clock_timestamp(), finished_at = NULL,
                lease_until = clock_timestamp() + make_interval(secs => ?)
            FROM candidate c WHERE j.id = c.id
            RETURNING j.id, j.session_id, j.owner_id, j.input_key, j.attempts, j.claim_token,
                      (SELECT revision FROM ai_runtime_configuration WHERE id = 1)
            """, (rs, n) -> new Claim(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class),
                rs.getString(4), rs.getInt(5), rs.getObject(6, UUID.class), rs.getLong(7)),
                MAX_ATTEMPTS, UUID.randomUUID(), leaseSeconds).stream().findFirst().orElse(null);
    }

    void updateProgress(Claim job, Progress progress) {
        db.update("""
            UPDATE skill_gap_jobs SET phase = ?, step = ?
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, progress.phase().name(), progress.step(), job.id(), job.token());
    }

    @Transactional
    public Input currentInput(Claim job) {
        if (!Boolean.TRUE.equals(db.queryForObject("""
                SELECT EXISTS (SELECT 1 FROM skill_gap_jobs WHERE id = ? AND status = 'RUNNING'
                    AND claim_token = ? AND lease_until > clock_timestamp())
                """, Boolean.class, job.id(), job.token()))) return null;
        Input in = input(job.session(), job.owner());
        if (!in.fixed() && key(in).equals(job.key())) return in;
        db.update("""
                UPDATE skill_gap_jobs SET status = 'FAILED', lease_until = NULL, claim_token = NULL,
                    finished_at = clock_timestamp(), failure_code = 'INPUT_CHANGED'
                WHERE id = ? AND claim_token = ? AND status = 'RUNNING'
                """, job.id(), job.token());
        return null;
    }

    @Transactional(rollbackFor = Exception.class)
    public void complete(Claim job, AnalyzeWithReportResponseDto result) throws JsonProcessingException {
        if (currentInput(job) == null) return;
        if (result == null || !job.session().toString().equals(result.analysisId())
                || result.skills() == null || result.report() == null)
            throw new IllegalStateException("Invalid analysis response");
        int won = db.update("""
            UPDATE skill_gap_jobs SET status = 'SUCCEEDED', result_json = CAST(? AS jsonb), lease_until = NULL, claim_token = NULL,
                finished_at = clock_timestamp(), failure_code = NULL
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, json.writeValueAsString(result), job.id(), job.token());
        if (won == 0) return;
        db.update("""
            INSERT INTO session_analyses (session_id, input_key, runtime_revision, skill_gap_json, gap_report_json, analyzed_at)
            VALUES (?, ?, ?, CAST(? AS jsonb), CAST(? AS jsonb), clock_timestamp())
            ON CONFLICT (session_id) DO UPDATE SET
                input_key = EXCLUDED.input_key,
                runtime_revision = EXCLUDED.runtime_revision,
                skill_gap_json = EXCLUDED.skill_gap_json,
                gap_report_json = EXCLUDED.gap_report_json,
                analyzed_at = clock_timestamp()
            """, job.session(), job.key(), job.runtimeRevision(),
                json.writeValueAsString(result.skills()), json.writeValueAsString(result.report()));
        db.update("""
            INSERT INTO analysis_push_deliveries(job_id, subscription_id)
            SELECT ?, id FROM analysis_push_subscriptions WHERE owner_id = ?
            ON CONFLICT DO NOTHING
            """, job.id(), job.owner());
    }

    public void retry(Claim job) {
        retry(job, Failure.PROCESSING_FAILED);
    }

    void retry(Claim job, Failure failure) {
        db.update("""
            UPDATE skill_gap_jobs SET status = CASE WHEN attempts >= ? THEN 'FAILED' ELSE 'PENDING' END,
                available_at = clock_timestamp() + make_interval(secs => attempts * 5), lease_until = NULL, claim_token = NULL,
                finished_at = CASE WHEN attempts >= ? THEN clock_timestamp() ELSE NULL END, failure_code = ?
            WHERE id = ? AND claim_token = ? AND status = 'RUNNING' AND lease_until > clock_timestamp()
            """, MAX_ATTEMPTS, MAX_ATTEMPTS, failure.name(), job.id(), job.token());
    }
}
