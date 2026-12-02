package fit.iuh.modules.hr.repository;

import fit.iuh.modules.hr.dto.HrDtos.*;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.web.server.ResponseStatusException;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Repository
@RequiredArgsConstructor
public class HrCaseRepository {
    public static final int PAGE_SIZE = 25;
    private static final String QUEUE = """
        FROM hr_submissions h
        JOIN application_profiles p ON p.id = h.profile_id AND p.deleted_at IS NULL
        JOIN users candidate ON candidate.id = p.user_id
        LEFT JOIN users assignee ON assignee.id = h.assignee_id
        LEFT JOIN users reviewer ON reviewer.id = h.decided_by
        """;
    private static final String LATEST_ANALYSIS = """
        LEFT JOIN LATERAL (
            SELECT status, phase, step FROM skill_gap_jobs j
            WHERE j.application_profile_id = p.id
            ORDER BY created_at DESC, id DESC LIMIT 1
        ) job ON true
        """;
    private static final String ENROLLED = " WHERE h.withdrawn_at IS NULL";
    private static final String ITEM_FIELDS = """
        SELECT p.id, p.role_title, p.company, p.matching_score, h.shared_at, h.assignee_id,
               assignee.username AS assignee_name, candidate.username AS candidate_name, h.decision,
               CASE WHEN job.status IN ('PENDING', 'RUNNING') THEN job.status
                    WHEN p.gap_report_json IS NOT NULL THEN 'READY'
                    WHEN job.status = 'FAILED' THEN 'FAILED' ELSE 'WAITING' END AS analysis_status,
               job.phase AS analysis_phase, job.step AS analysis_step
        """;
    private static final String DETAIL_FIELDS = ITEM_FIELDS + """
             ,
               reviewer.username AS decided_name, h.decision_reason, h.decided_at, h.criteria_revision,
               h.applied_version, h.applied_rules::text AS applied_rules, h.draft_rules::text AS draft_rules,
               p.gap_report_json::text AS report
        """;
    private final JdbcTemplate db;

    public record CaseRow(QueueItem item, DecisionRecord decision, String report,
                          int revision, int version, String applied, String draft) {}
    public record InterviewRow(UUID id, int attempt, Integer score, String state) {}

    public Page page(QueueFilter filter, int page) {
        String condition = switch (filter) {
            case OPEN -> " AND h.decision IS NULL";
            case DECIDED -> " AND h.decision IS NOT NULL";
            default -> "";
        };
        var items = db.query(ITEM_FIELDS + QUEUE + LATEST_ANALYSIS + ENROLLED + condition + " ORDER BY h.shared_at DESC, p.id LIMIT ? OFFSET ?",
                (rs, n) -> item(rs), PAGE_SIZE, (long) page * PAGE_SIZE);
        long count = db.queryForObject("SELECT count(*) " + QUEUE + ENROLLED + condition, Long.class);
        return new Page(items, count);
    }

    public CaseRow require(UUID id, boolean lock) {
        final String query = DETAIL_FIELDS + QUEUE + LATEST_ANALYSIS + ENROLLED + " AND h.profile_id = ?"
                + (lock ? " FOR UPDATE OF p, h" : "");
        return db.query(query, (rs, n) -> {
            var item = item(rs);
            var decision = item.decision() == null ? null : new DecisionRecord(item.decision(), rs.getString("decision_reason"),
                    rs.getString("decided_name"), rs.getObject("decided_at", OffsetDateTime.class));
            return new CaseRow(item, decision, rs.getString("report"), rs.getInt("criteria_revision"),
                    rs.getInt("applied_version"), rs.getString("applied_rules"), rs.getString("draft_rules"));
        }, id).stream().findFirst().orElseThrow(HrCaseRepository::notFound);
    }

    public Documents documents(UUID id) {
        return db.queryForObject("""
            SELECT r.file_name, r.raw_text AS cv, jd.title, jd.raw_text AS jd
            FROM application_profiles p JOIN resumes r ON r.id = p.resume_id
            JOIN job_descriptions jd ON jd.id = p.jd_id WHERE p.id = ?
            """, (rs, n) -> new Documents(rs.getString("file_name"), rs.getString("cv"),
                rs.getString("title"), rs.getString("jd")), id);
    }

    public List<Reviewer> reviewers() {
        return db.query("SELECT id, username FROM users WHERE role = 'HR' AND locked_at IS NULL ORDER BY username, id",
                (rs, n) -> new Reviewer(rs.getObject("id", UUID.class), rs.getString("username")));
    }

    public boolean canAssign(UUID reviewer) {
        return Boolean.TRUE.equals(db.queryForObject(
                "SELECT EXISTS (SELECT 1 FROM users WHERE id = ? AND role = 'HR' AND locked_at IS NULL)", Boolean.class, reviewer));
    }

    public void assign(UUID id, UUID reviewer, UUID actor) {
        db.update("UPDATE hr_submissions SET assignee_id = ?, assigned_by = ?, assigned_at = clock_timestamp() WHERE profile_id = ?",
                reviewer, actor, id);
    }

    public void decide(UUID id, DecisionInput input, UUID actor) {
        db.update("""
            UPDATE hr_submissions SET decision = ?, decision_reason = ?, decided_by = ?, decided_at = clock_timestamp()
            WHERE profile_id = ?
            """, input.decision().name(), input.reason().strip(), actor, id);
    }

    public boolean saveFinding(UUID id, FindingInput input, UUID actor) {
        return db.update("""
            INSERT INTO hr_skill_reviews(profile_id, skill_code, finding, reviewed_by)
            SELECT application_profile_id, skill_code, ?, ? FROM profile_skills
            WHERE application_profile_id = ? AND skill_code = ?
            ON CONFLICT (profile_id, skill_code) DO UPDATE SET
                finding = EXCLUDED.finding, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = clock_timestamp()
            """, input.finding().name(), actor, id, input.skillId()) > 0;
    }

    public Map<String, Finding> findings(UUID id) {
        return db.query("SELECT skill_code, finding FROM hr_skill_reviews WHERE profile_id = ?", rs -> {
            var findings = new HashMap<String, Finding>();
            while (rs.next()) findings.put(rs.getString(1), Finding.valueOf(rs.getString(2)));
            return findings;
        }, id);
    }

    public void saveCriteria(UUID id, String rules, boolean apply) {
        db.update("""
            UPDATE hr_submissions SET criteria_revision = criteria_revision + 1, draft_rules = CAST(? AS jsonb),
                applied_rules = CASE WHEN ? THEN CAST(? AS jsonb) ELSE applied_rules END,
                applied_version = applied_version + CASE WHEN ? THEN 1 ELSE 0 END
            WHERE profile_id = ?
            """, rules, apply, rules, apply, id);
    }

    public InterviewRow latestInterview(UUID profileId) {
        return db.query("""
            SELECT id, attempt_number, weighted_readiness_percent, public_json::text AS state
            FROM interview_sessions WHERE application_profile_id = ? AND session_purpose = 'ASSESSMENT'
              AND ended_at IS NOT NULL AND status IN ('COMPLETED', 'STOPPED_EARLY')
            ORDER BY attempt_number DESC LIMIT 1
            """, (rs, n) -> {
                int score = rs.getInt("weighted_readiness_percent");
                Integer readiness = rs.wasNull() ? null : score;
                return new InterviewRow(rs.getObject("id", UUID.class), rs.getInt("attempt_number"), readiness, rs.getString("state"));
            }, profileId)
                .stream().findFirst().orElse(null);
    }

    public List<Mark> interviewEvidence(UUID interviewId) {
        return db.query("""
            SELECT assessment.skill_code, t.question_text, e.response_excerpt, coalesce(c.description, e.criterion_code) AS criterion,
                   e.rationale, e.observation, e.performance
            FROM interview_evidences e JOIN interview_turns t ON t.id = e.turn_id
            LEFT JOIN interview_objective_assessments assessment ON assessment.session_id = t.session_id
                AND assessment.objective_code = t.objective_code
            LEFT JOIN profile_criteria c ON c.id = e.profile_criterion_id
            WHERE t.session_id = ? AND NOT t.is_pending
            ORDER BY t.turn_index, e.criterion_code, e.id
            """, (rs, n) -> new Mark(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                rs.getString(5), rs.getString(6), rs.getString(7)), interviewId);
    }

    public static ResponseStatusException notFound() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy hồ sơ trong hàng đợi HR.");
    }

    private static QueueItem item(ResultSet rs) throws SQLException {
        UUID assigneeId = rs.getObject("assignee_id", UUID.class);
        String decision = rs.getString("decision");
        var score = rs.getBigDecimal("matching_score");
        return new QueueItem(rs.getObject("id", UUID.class), rs.getString("candidate_name"), rs.getString("role_title"),
                rs.getString("company"), score == null ? null : score.doubleValue(), rs.getObject("shared_at", OffsetDateTime.class),
                assigneeId == null ? null : new Reviewer(assigneeId, rs.getString("assignee_name")),
                decision == null ? null : Decision.valueOf(decision), new AnalysisProgress(
                    AnalysisStatus.valueOf(rs.getString("analysis_status")), rs.getString("analysis_phase"), rs.getString("analysis_step")));
    }
}
