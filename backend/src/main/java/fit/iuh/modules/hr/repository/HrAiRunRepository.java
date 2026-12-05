package fit.iuh.modules.hr.repository;

import fit.iuh.modules.hr.dto.HrAiRunDtos.Kind;
import fit.iuh.modules.hr.dto.HrAiRunDtos.Question;
import fit.iuh.modules.hr.dto.HrAiRunDtos.Run;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

@Repository
@RequiredArgsConstructor
public class HrAiRunRepository {
    private final JdbcTemplate db;

    public record AnalysisData(String extraction, String result) {}

    public List<Run> page(UUID profileId, Kind kind, long offset, int limit) {
        String query = kind == Kind.ANALYSIS ? """
            SELECT id, status, COALESCE(claimed_at, created_at), finished_at, NULL::integer
            FROM skill_gap_jobs WHERE application_profile_id = ?
            ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?
            """ : """
            SELECT id, status, started_at, ended_at, attempt_number
            FROM interview_sessions
            WHERE application_profile_id = ?
              AND session_purpose = 'ASSESSMENT'
              AND status NOT IN ('NOT_STARTED', 'CANCELLED')
            ORDER BY attempt_number DESC, id DESC LIMIT ? OFFSET ?
            """;
        return db.query(query, (rs, row) -> new Run(rs.getObject(1, UUID.class), rs.getString(2),
                rs.getObject(3, OffsetDateTime.class), rs.getObject(4, OffsetDateTime.class),
                rs.getObject(5, Integer.class)), profileId, limit, offset);
    }

    public AnalysisData analysis(UUID profileId, UUID runId) {
        return db.query("""
            SELECT read_skill_gap_payload(id, 'EXTRACTION'), read_skill_gap_payload(id, 'RESULT')
            FROM skill_gap_jobs
            WHERE application_profile_id = ? AND id = ?
            """, (rs, row) -> new AnalysisData(rs.getString(1), rs.getString(2)), profileId, runId)
                .stream().findFirst().orElseThrow(HrCaseRepository::notFound);
    }

    public List<Question> questions(UUID profileId, UUID runId) {
        var rows = db.query("""
            SELECT t.external_turn_id, t.turn_index, t.question_text, t.question_mode, t.question_depth::integer,
                   t.objective_code, t.created_at
            FROM interview_sessions s
            LEFT JOIN interview_turns t ON t.session_id = s.id AND btrim(t.question_text) <> ''
            WHERE s.application_profile_id = ? AND s.id = ?
              AND s.session_purpose = 'ASSESSMENT'
              AND s.status NOT IN ('NOT_STARTED', 'CANCELLED')
            ORDER BY t.turn_index, t.created_at, t.id
            """, (rs, row) -> new Question(rs.getString(1), rs.getInt(2), rs.getString(3),
                rs.getString(4), rs.getObject(5, Integer.class), rs.getString(6),
                rs.getObject(7, OffsetDateTime.class)), profileId, runId);
        if (rows.isEmpty()) throw HrCaseRepository.notFound();
        return rows.stream().filter(question -> question.id() != null).toList();
    }
}
