package fit.iuh.modules.hr.repository;

import fit.iuh.modules.hr.dto.HrStageEvaluationDtos.EvaluationItem;
import fit.iuh.modules.hr.dto.HrStageEvaluationDtos.Stage;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Repository
@RequiredArgsConstructor
public class HrStageEvaluationRepository {
    private final JdbcTemplate db;

    public List<EvaluationItem> findByProfile(UUID profileId) {
        return db.query("""
                SELECT e.stage,
                       e.score,
                       e.comment,
                       COALESCE(u.username, 'Chuyên gia HR') AS reviewer_name,
                       u.email AS reviewer_email,
                       e.reviewed_at
                FROM hr_stage_evaluations e
                LEFT JOIN users u ON u.id = e.reviewer_id
                WHERE e.application_profile_id = ?
                ORDER BY CASE e.stage
                    WHEN 'SKILL_EXTRACTION' THEN 1
                    WHEN 'SKILL_GAP' THEN 2
                    WHEN 'QUESTION_GENERATION' THEN 3
                    WHEN 'INTERVIEW_PERFORMANCE' THEN 4
                    ELSE 99
                END
                """, (rs, rowNum) -> {
            Timestamp ts = rs.getTimestamp("reviewed_at");
            Instant reviewedAt = ts == null ? null : ts.toInstant();
            return new EvaluationItem(
                    Stage.valueOf(rs.getString("stage")),
                    rs.getInt("score"),
                    rs.getString("comment"),
                    rs.getString("reviewer_name"),
                    rs.getString("reviewer_email"),
                    reviewedAt
            );
        }, profileId);
    }

    public void upsert(UUID profileId, Stage stage, int score, String comment, UUID reviewerId) {
        db.update("""
                INSERT INTO hr_stage_evaluations (
                    application_profile_id, stage, score, comment, reviewer_id, reviewed_at
                )
                VALUES (?, ?, ?, ?, ?, clock_timestamp())
                ON CONFLICT (application_profile_id, stage)
                DO UPDATE SET
                    score = EXCLUDED.score,
                    comment = EXCLUDED.comment,
                    reviewer_id = EXCLUDED.reviewer_id,
                    reviewed_at = clock_timestamp()
                """, profileId, stage.name(), score, comment == null ? "" : comment.strip(), reviewerId);
    }
}
