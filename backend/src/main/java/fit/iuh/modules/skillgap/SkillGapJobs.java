package fit.iuh.modules.skillgap;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyConfigService;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.evidence.EvidenceInputs;
import fit.iuh.modules.skillgap.dto.SkillGapDtos;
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

    @Value("${app.skill-gap.pipeline-version:3}")
    private String pipelineVersion;

    record Input(String cv, String jd, UUID profileId, String skills, String report,
                 String cachedKey, long cachedRevision, boolean fixed) {}
    public record Status(UUID job_id, String status, JsonNode result, Phase phase, String step) {}
    public record Submission(JsonNode cached, Status job) {}
    record Claim(UUID id, UUID profile, UUID owner, String key, int attempt, UUID token, long runtimeRevision) {}

    private Input input(UUID profile, UUID owner) {
        return db.query("""
            SELECT coalesce(r.raw_text, '') AS cv,
                   coalesce(d.raw_text, '') AS jd,
                   p.id AS profile_id,
                   p.gap_report_json::text AS report,
                   p.input_key AS cached_key,
                   p.runtime_revision AS cached_revision,
                   p.status = 'ACTIVE' AS fixed
            FROM application_profiles p
            JOIN resumes r ON r.id = p.resume_id
            JOIN job_descriptions d ON d.id = p.jd_id
            WHERE p.id = ? AND p.user_id = ? AND p.deleted_at IS NULL FOR UPDATE OF p
            """, (rs, n) -> {
                UUID profileId = rs.getObject("profile_id", UUID.class);
                String report = rs.getString("report");
                var skills = rubricSync.reconstructSkillsNode(profileId);
                return new Input(
                        rs.getString("cv"),
                        rs.getString("jd"),
                        profileId,
                        report == null || skills.isEmpty() ? null : skills.toString(),
                        report,
                        rs.getString("cached_key"),
                        rs.getLong("cached_revision"),
                        rs.getBoolean("fixed")
                );
            }, profile, owner)
                .stream().findFirst().orElseThrow(() -> new ResourceNotFoundException("Application profile not found"));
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
    public Submission submit(UUID profile, UUID owner, boolean refresh) throws JsonProcessingException {
        db.query("SELECT pg_advisory_xact_lock_shared(?)", (ResultSet row) -> {}, SUBMISSION_LOCK);
        Input in = input(profile, owner);
        if (refresh && in.fixed()) throw new ResponseStatusException(HttpStatus.CONFLICT, "Profile analysis is fixed");
        long revision = aiPolicy.revision();
        String key = key(in);
        var existing = db.query("""
            SELECT id, status, result_json::text AS result_json, phase, step FROM skill_gap_jobs
            WHERE application_profile_id = ? AND owner_id = ? AND input_key = ? AND status IN ('PENDING', 'RUNNING')
            """, this::statusRow, profile, owner, key);
        if (!existing.isEmpty()) return new Submission(null, existing.getFirst());
        if (!refresh && in.skills() != null && in.report() != null &&
                (in.fixed() || revision == in.cachedRevision() && (in.cachedKey() == null || key.equals(in.cachedKey())))) {
            var cached = json.createObjectNode().put("analysis_id", profile.toString());
            try {
                cached.set("skills", json.readTree(in.skills()));
                cached.set("report", json.readTree(in.report()));
                if (cached.path("skills").isArray() && cached.path("report").isObject()
                        && (in.fixed() || !EvidenceInputs.hasIncompleteJdCoverage(cached.path("skills"))))
                    return new Submission(cached, null);
            } catch (JsonProcessingException ex) {
                if (in.fixed()) throw ex;
            }
        }
        if (in.fixed()) throw new IllegalStateException("Invalid fixed profile analysis");
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO skill_gap_jobs(id, application_profile_id, owner_id, input_key, status) VALUES (?, ?, ?, ?, 'PENDING')",
                id, profile, owner, key);
        return new Submission(null, new Status(id, "PENDING", null, null, null));
    }

    public Status status(UUID profile, UUID owner, UUID job) {
        return db.query("""
            SELECT j.id, j.status, j.result_json::text AS result_json, j.phase, j.step
            FROM skill_gap_jobs j
            WHERE j.id = ? AND j.application_profile_id = ? AND j.owner_id = ?
            """, this::statusRow, job, profile, owner).stream().findFirst()
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found"));
    }

    private Status statusRow(ResultSet rs, int row) throws SQLException {
        String result = rs.getString("result_json");
        String status = rs.getString("status");
        String phase = "RUNNING".equals(status) ? rs.getString("phase") : null;
        try {
            JsonNode analysis = result == null ? null : json.readTree(result);
            if (analysis != null) analysis.path("skills").forEach(SkillGapDtos::removeLegacyTaskDescriptions);
            return new Status(rs.getObject("id", UUID.class), status, analysis, phase == null ? null : Phase.valueOf(phase),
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
            RETURNING j.id, j.application_profile_id, j.owner_id, j.input_key, j.attempts, j.claim_token,
                      (SELECT revision FROM ai_runtime_configuration WHERE id = 1)
            """, (rs, n) -> new Claim(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class),
                rs.getString(4), rs.getInt(5), rs.getObject(6, UUID.class), rs.getLong(7)),
                MAX_ATTEMPTS, UUID.randomUUID(), leaseSeconds).stream().findFirst().orElse(null);
    }

    void updateProgress(Claim job, Progress progress) {
        var extraction = progress.extraction();
        String snapshot = extraction != null && extraction.isObject() ? extraction.toString() : null;
        db.update("""
            UPDATE skill_gap_jobs SET phase = ?, step = ?, extraction_json = COALESCE(CAST(? AS jsonb), extraction_json)
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, progress.phase().name(), progress.step(), snapshot, job.id(), job.token());
    }

    @Transactional
    public Input currentInput(Claim job) {
        if (!Boolean.TRUE.equals(db.queryForObject("""
                SELECT EXISTS (SELECT 1 FROM skill_gap_jobs WHERE id = ? AND status = 'RUNNING'
                    AND claim_token = ? AND lease_until > clock_timestamp())
                """, Boolean.class, job.id(), job.token()))) return null;
        Input in = input(job.profile(), job.owner());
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
        if (result == null || !job.profile().toString().equals(result.analysisId())
                || result.skills() == null || result.report() == null)
            throw new IllegalStateException("Invalid analysis response");
        int won = db.update("""
            UPDATE skill_gap_jobs SET status = 'SUCCEEDED', result_json = CAST(? AS jsonb), lease_until = NULL, claim_token = NULL,
                finished_at = clock_timestamp(), failure_code = NULL
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, json.writeValueAsString(result), job.id(), job.token());
        if (won == 0) return;
        var skillsNode = json.valueToTree(result.skills());
        var reportNode = json.valueToTree(result.report());
        db.update("DELETE FROM profile_skills WHERE application_profile_id = ?", job.profile());
        db.update("""
            UPDATE application_profiles SET input_key = ?, runtime_revision = ?, analyzed_at = clock_timestamp(),
                gap_report_json = CAST(? AS jsonb), matching_score = ?, analysis_degraded = ?
            WHERE id = ? AND user_id = ? AND status = 'DRAFT'
            """, job.key(), job.runtimeRevision(), json.writeValueAsString(result.report()),
                ProfileRubricSyncService.extractMatchingScore(reportNode),
                ProfileRubricSyncService.extractDegraded(reportNode), job.profile(), job.owner());
        rubricSync.syncSkills(job.profile(), skillsNode);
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
