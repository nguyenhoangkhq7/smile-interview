package fit.iuh.modules.skillgap;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyConfigService;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.evidence.EvidenceInputs;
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

import java.math.BigDecimal;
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

    @Value("${app.skill-gap.pipeline-version:11}")
    private String pipelineVersion;

    record Input(String cv, String jd, UUID profileId, JsonNode skills, JsonNode report,
                 String cachedKey, long cachedRevision, UUID analysisVersion, boolean fixed) {}
    public record Status(UUID job_id, String status, JsonNode result, Phase phase, String step) {}
    public record Submission(JsonNode cached, Status job) {}
    record Claim(UUID id, UUID profile, UUID owner, String key, int attempt, UUID token, long runtimeRevision,
                 boolean forceRefresh) {}

    private Input input(UUID profile, UUID owner) {
        return db.query("""
            SELECT coalesce(r.raw_text, '') AS cv,
                   coalesce(d.raw_text, '') AS jd,
                   p.id AS profile_id,
                   p.analysis_input_key AS cached_key,
                   p.analysis_version,
                   coalesce(p.analysis_runtime_revision, 0) AS cached_revision,
                   (p.analysis_analyzed_at IS NOT NULL AND (
                       p.status = 'ACTIVE' OR
                       p.analysis_analyzed_at >= date_trunc('month', now(), 'Asia/Ho_Chi_Minh') OR
                       r.raw_text !~* '([-–—−]|to|until|đến|tới)\\s*(present|current(ly)?|ongoing|now|to date|đến nay|nay|hiện tại|hiện nay)\\M'
                   )) AS has_report,
                   p.status = 'ACTIVE' AS fixed
            FROM application_profiles p
            JOIN resumes r ON r.id = p.resume_id
            JOIN job_descriptions d ON d.id = p.jd_id
            WHERE p.id = ? AND r.user_id = ? AND p.deleted_at IS NULL FOR UPDATE OF p
            """, (rs, n) -> {
                UUID profileId = rs.getObject("profile_id", UUID.class);
                boolean hasReport = rs.getBoolean("has_report");
                JsonNode report = hasReport ? rubricSync.reconstructReportNode(profileId) : null;
                JsonNode skills = hasReport ? rubricSync.reconstructSkillsNode(profileId) : null;
                return new Input(
                        rs.getString("cv"),
                        rs.getString("jd"),
                        profileId,
                        report == null || skills == null || skills.isEmpty() ? null : skills,
                        report,
                        rs.getString("cached_key"),
                        rs.getLong("cached_revision"),
                        rs.getObject("analysis_version", UUID.class),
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
            SELECT id, application_profile_id, status,
                   NULLIF(coalesce(phase_override, skill_gap_step_phase(step)), 'UNSPECIFIED') AS phase, step
            FROM skill_gap_jobs
            WHERE application_profile_id = ? AND input_key = ? AND status IN ('PENDING', 'RUNNING')
            """, this::statusRow, profile, key);
        if (!existing.isEmpty()) {
            Status job = existing.getFirst();
            if (refresh && "PENDING".equals(job.status())) {
                db.update("UPDATE skill_gap_jobs SET force_refresh = TRUE WHERE id = ? AND status = 'PENDING'",
                        job.job_id());
            }
            return new Submission(null, job);
        }
        if (!refresh && in.skills() != null && in.report() != null && in.analysisVersion() != null &&
                (in.fixed() || revision == in.cachedRevision() && (in.cachedKey() == null || key.equals(in.cachedKey())))) {
            var cached = json.createObjectNode().put("analysis_id", profile.toString())
                    .put("analysis_version", in.analysisVersion().toString());
            cached.set("skills", in.skills());
            cached.set("report", in.report());
            if (cached.path("skills").isArray() && cached.path("report").isObject()
                    && (in.fixed() || !EvidenceInputs.hasIncompleteJdCoverage(cached.path("skills")))) {
                return new Submission(cached, null);
            }
        }
        if (in.fixed()) throw new IllegalStateException("Invalid fixed profile analysis");
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO skill_gap_jobs(id, application_profile_id, input_key, status, force_refresh) "
                        + "VALUES (?, ?, ?, 'PENDING', ?)", id, profile, key, refresh);
        return new Submission(null, new Status(id, "PENDING", null, null, null));
    }

    @Transactional(readOnly = true)
    public Status status(UUID profile, UUID owner, UUID job) {
        return db.query("""
            SELECT j.id, j.status,
                   CASE WHEN j.status = 'SUCCEEDED' THEN read_skill_gap_payload(j.id, 'RESULT') END AS result,
                   NULLIF(coalesce(j.phase_override, skill_gap_step_phase(j.step)), 'UNSPECIFIED') AS phase, j.step
            FROM skill_gap_jobs j
            WHERE j.id = ? AND j.application_profile_id = ? AND application_profile_owner(j.application_profile_id) = ?
            """, this::statusRow, job, profile, owner).stream().findFirst()
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found"));
    }

    private Status statusRow(ResultSet rs, int row) throws SQLException {
        UUID jobId = rs.getObject("id", UUID.class);
        String status = rs.getString("status");
        String phase = "RUNNING".equals(status) ? rs.getString("phase") : null;
        JsonNode analysis = null;
        if ("SUCCEEDED".equals(status)) {
            String payload = rs.getString("result");
            if (payload != null) {
                try {
                    analysis = json.readValue(payload, com.fasterxml.jackson.databind.node.ObjectNode.class)
                            .put("analysis_version", jobId.toString());
                } catch (JsonProcessingException ex) {
                    throw new SQLException("Invalid saved analysis result", ex);
                }
            }
        }
        return new Status(jobId, status, analysis, phase == null ? null : Phase.valueOf(phase),
                phase == null ? null : rs.getString("step"));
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
            UPDATE skill_gap_jobs j SET status = 'RUNNING', attempts = attempts + 1, priority_at = NULL,
                phase_override = NULL, step = NULL,
                claim_token = ?, claimed_at = clock_timestamp(), finished_at = NULL,
                lease_until = clock_timestamp() + make_interval(secs => ?)
            FROM candidate c WHERE j.id = c.id
            RETURNING j.id, j.application_profile_id, application_profile_owner(j.application_profile_id),
                      j.input_key, j.attempts, j.claim_token,
                      (SELECT revision FROM ai_runtime_configuration WHERE id = 1), j.force_refresh
            """, (rs, n) -> new Claim(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class),
                rs.getString(4), rs.getInt(5), rs.getObject(6, UUID.class), rs.getLong(7), rs.getBoolean(8)),
                MAX_ATTEMPTS, UUID.randomUUID(), leaseSeconds).stream().findFirst().orElse(null);
    }

    @Transactional
    void updateProgress(Claim job, Progress progress) {
        var extraction = progress.extraction();
        int updated = db.update("""
            UPDATE skill_gap_jobs SET phase_override = NULLIF(CAST(? AS text), skill_gap_step_phase(?)), step = ?
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, progress.phase().name(), progress.step(), progress.step(), job.id(), job.token());
        if (updated != 0 && extraction != null && extraction.isObject()) {
            db.query("SELECT store_skill_gap_payload(?, 'EXTRACTION', CAST(? AS jsonb))",
                    rs -> {}, job.id(), extraction.toString());
        }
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
        var skillsNode = json.valueToTree(result.skills());
        var reportNode = json.valueToTree(result.report());
        BigDecimal matchingScore = ProfileRubricSyncService.extractMatchingScore(reportNode);
        boolean degraded = ProfileRubricSyncService.extractDegraded(reportNode);
        int skillCount = result.skills().size();
        int won = db.update("""
            UPDATE skill_gap_jobs
            SET status = 'SUCCEEDED',
                skill_count = ?,
                matching_score = ?,
                degraded = ?,
                lease_until = NULL,
                claim_token = NULL,
                finished_at = clock_timestamp(),
                failure_code = NULL
            WHERE id = ? AND status = 'RUNNING' AND claim_token = ? AND lease_until > clock_timestamp()
            """, skillCount, matchingScore, degraded, job.id(), job.token());
        if (won == 0) return;
        db.query("SELECT store_skill_gap_payload(?, 'RESULT', CAST(? AS jsonb))",
                rs -> {}, job.id(), json.writeValueAsString(result));
        boolean draftOwned = Boolean.TRUE.equals(db.queryForObject("""
            SELECT EXISTS (SELECT 1 FROM application_profiles WHERE id = ? AND resume_owner(resume_id) = ? AND status = 'DRAFT')
            """, Boolean.class, job.profile(), job.owner()));
        if (draftOwned) {
            rubricSync.syncAnalysis(job.profile(), job.key(), job.runtimeRevision(), skillsNode, reportNode, job.id());
        }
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
