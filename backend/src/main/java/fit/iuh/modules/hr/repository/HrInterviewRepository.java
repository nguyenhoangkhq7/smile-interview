package fit.iuh.modules.hr.repository;

import fit.iuh.modules.hr.dto.HrInterviewDtos.Evidence;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Repository
@RequiredArgsConstructor
public class HrInterviewRepository {
    private final JdbcTemplate db;

    public record SessionHead(UUID id, int attempt, String purpose, String status, long version,
                              OffsetDateTime startedAt, OffsetDateTime endedAt, String submissionStatus) {
        public String revision() { return id + ":" + version + ":" + status + ":" + submissionStatus; }
    }

    public record Head(String candidate, String position, SessionHead session) {}

    public record SavedTurn(String id, int number, String mode, String question, String answer, String code,
                            String feedback, boolean pending) {}

    public Head head(UUID profileId) {
        return db.query("""
            SELECT u.username, p.role_title, s.id, s.attempt_number, s.session_purpose, s.status,
                   s.state_version, s.started_at, s.ended_at, s.submission_status
            FROM application_profiles p
            JOIN users u ON u.id = resume_owner(p.resume_id)
            LEFT JOIN LATERAL (
                SELECT id, attempt_number, session_purpose, status, state_version, started_at, ended_at,
                       read_relational_member_text(public_payload_id, ARRAY['submission', 'status']) AS submission_status
                FROM interview_sessions
                WHERE application_profile_id = p.id
                  AND session_purpose = 'ASSESSMENT'
                  AND status NOT IN ('NOT_STARTED', 'CANCELLED')
                ORDER BY attempt_number DESC LIMIT 1
            ) s ON true
            WHERE p.id = ? AND p.deleted_at IS NULL AND p.hr_withdrawn_at IS NULL AND p.status <> 'PRACTICE' AND p.resume_id IS NOT NULL
            """, (rs, index) -> {
            UUID id = rs.getObject("id", UUID.class);
            var session = id == null ? null : new SessionHead(id, rs.getInt("attempt_number"),
                    rs.getString("session_purpose"), rs.getString("status"), rs.getLong("state_version"),
                    rs.getObject("started_at", OffsetDateTime.class), rs.getObject("ended_at", OffsetDateTime.class),
                    rs.getString("submission_status"));
            return new Head(rs.getString("username"), rs.getString("role_title"), session);
        }, profileId).stream().findFirst().orElseThrow(HrCaseRepository::notFound);
    }

    public String publicState(UUID sessionId) {
        return db.queryForObject("SELECT read_relational_payload(public_payload_id)::text FROM interview_sessions WHERE id = ?",
                String.class, sessionId);
    }

    public List<SavedTurn> turns(UUID sessionId) {
        return db.query("""
            SELECT external_turn_id, turn_index, question_mode, question_text, answer_text, submitted_code,
                   feedback_text, is_pending
            FROM interview_turns WHERE session_id = ? ORDER BY turn_index, created_at, id
            """, (rs, index) -> new SavedTurn(rs.getString("external_turn_id"), rs.getInt("turn_index"),
                rs.getString("question_mode"), rs.getString("question_text"), rs.getString("answer_text"),
                rs.getString("submitted_code"), rs.getString("feedback_text"), rs.getBoolean("is_pending")), sessionId);
    }

    public Map<String, List<Evidence>> evidence(UUID sessionId) {
        return db.query("""
            SELECT t.external_turn_id, COALESCE(c.description, e.criterion_code) AS criterion,
                   e.observation, e.performance, e.response_excerpt, e.rationale
            FROM interview_turns t
            JOIN interview_evidences e ON e.turn_id = t.id
            LEFT JOIN profile_criteria c ON c.id = e.profile_criterion_id
            WHERE t.session_id = ?
            ORDER BY c.sort_order NULLS LAST, e.criterion_code, e.observation, e.performance, e.response_excerpt, e.id
            """, rs -> {
            Map<String, List<Evidence>> result = new HashMap<>();
            while (rs.next()) {
                result.computeIfAbsent(rs.getString("external_turn_id"), id -> new ArrayList<>()).add(
                        new Evidence(rs.getString("criterion"), rs.getString("observation"), rs.getString("performance"),
                                rs.getString("response_excerpt"), rs.getString("rationale")));
            }
            return result;
        }, sessionId);
    }
}
