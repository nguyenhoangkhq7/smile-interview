package fit.iuh.modules.admin.hrresults.repository;

import fit.iuh.modules.admin.hrresults.dto.AdminHrResultsDtos.*;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;

@Repository
@RequiredArgsConstructor
public class AdminHrResultsRepository {
    private static final List<String> STAGES = List.of(
            "SKILL_EXTRACTION",
            "SKILL_GAP",
            "QUESTION_GENERATION",
            "INTERVIEW_PERFORMANCE"
    );
    private static final Map<String, String> BUILTIN_LABELS = Map.of(
            "screening", "Sàng lọc nhanh",
            "coding", "Luyện Coding",
            "design", "Thiết kế hệ thống",
            "behavioral", "Hành vi STAR",
            "full-mock", "Phỏng vấn đầy đủ"
    );

    private final JdbcTemplate jdbc;

    public List<StageEvaluationItem> findStageEvaluations(int limit) {
        return jdbc.query("""
                SELECT e.id,
                       p.id AS profile_id,
                       p.title AS profile_title,
                       p.role_title,
                       p.company,
                       COALESCE(cand.username, 'Ứng viên') AS candidate_name,
                       cand.email AS candidate_email,
                       e.stage,
                       e.score,
                       e.comment,
                       COALESCE(rev.username, 'Chuyên gia HR') AS reviewer_name,
                       rev.email AS reviewer_email,
                       e.reviewed_at
                FROM hr_stage_evaluations e
                JOIN application_profiles p ON p.id = e.application_profile_id
                LEFT JOIN resumes r ON r.id = p.resume_id
                LEFT JOIN users cand ON cand.id = r.user_id
                LEFT JOIN users rev ON rev.id = e.reviewer_id
                WHERE p.deleted_at IS NULL
                ORDER BY e.reviewed_at DESC, e.id DESC
                LIMIT ?
                """, (rs, rowNum) -> new StageEvaluationItem(
                rs.getObject("id", UUID.class),
                rs.getObject("profile_id", UUID.class),
                rs.getString("profile_title"),
                rs.getString("role_title"),
                rs.getString("company"),
                rs.getString("candidate_name"),
                rs.getString("candidate_email"),
                rs.getString("stage"),
                rs.getInt("score"),
                rs.getString("comment"),
                rs.getString("reviewer_name"),
                rs.getString("reviewer_email"),
                toInstant(rs.getTimestamp("reviewed_at"))
        ), limit);
    }

    public List<InterviewPresetItem> findSystemPresets() {
        return jdbc.query("""
                SELECT system_preset_key,
                       preset_label,
                       is_custom_preset,
                       preset_revision,
                       interaction_mode,
                       session_purpose,
                       focused_question_mode,
                       max_questions,
                       duration_seconds,
                       max_questions_per_objective,
                       include_mastered_skills,
                       include_behavioral_in_mixed
                FROM interview_configurations
                WHERE system_preset_key IS NOT NULL
                ORDER BY CASE system_preset_key
                    WHEN 'screening' THEN 1
                    WHEN 'coding' THEN 2
                    WHEN 'design' THEN 3
                    WHEN 'behavioral' THEN 4
                    WHEN 'full-mock' THEN 5
                    ELSE 100
                END, id ASC
                """, (rs, rowNum) -> {
            String key = rs.getString("system_preset_key");
            String storedLabel = rs.getString("preset_label");
            String label = (storedLabel != null && !storedLabel.isBlank())
                    ? storedLabel
                    : BUILTIN_LABELS.getOrDefault(key, key);
            return new InterviewPresetItem(
                    key,
                    label,
                    rs.getBoolean("is_custom_preset"),
                    rs.getInt("preset_revision"),
                    rs.getString("interaction_mode"),
                    rs.getString("session_purpose"),
                    rs.getString("focused_question_mode"),
                    rs.getInt("max_questions"),
                    rs.getInt("duration_seconds"),
                    rs.getInt("max_questions_per_objective"),
                    rs.getBoolean("include_mastered_skills"),
                    rs.getBoolean("include_behavioral_in_mixed")
            );
        });
    }

    public List<HrDrillItem> findHrDrills(int limit) {
        return jdbc.query("""
                SELECT t.id,
                       t.skill,
                       t.objective,
                       t.kind,
                       t.published,
                       t.revision,
                       t.choice_a,
                       t.choice_b,
                       t.choice_c,
                       t.choice_d,
                       t.correct_index,
                       t.explanation,
                       COALESCE(u.username, 'Chuyên gia HR') AS owner_name,
                       u.email AS owner_email,
                       (SELECT count(*) FROM study_drill_attempts a WHERE a.template_id = t.id) AS attempts
                FROM study_drill_templates t
                JOIN users u ON u.id = t.owner_id
                WHERE u.role = 'HR'
                ORDER BY t.published DESC, t.id DESC
                LIMIT ?
                """, (rs, rowNum) -> {
            int rawCorrect = rs.getInt("correct_index");
            Integer correctIndex = rs.wasNull() ? null : rawCorrect;
            return new HrDrillItem(
                    rs.getLong("id"),
                    rs.getString("skill"),
                    rs.getString("objective"),
                    rs.getString("kind"),
                    rs.getBoolean("published"),
                    rs.getInt("revision"),
                    rs.getString("choice_a"),
                    rs.getString("choice_b"),
                    rs.getString("choice_c"),
                    rs.getString("choice_d"),
                    correctIndex,
                    rs.getString("explanation"),
                    rs.getString("owner_name"),
                    rs.getString("owner_email"),
                    rs.getLong("attempts")
            );
        }, limit);
    }

    public Summary summarize() {
        Map<String, StageAverage> byStage = new HashMap<>();
        jdbc.query("""
                SELECT e.stage, count(*) AS cnt, avg(e.score)::numeric(5,2) AS avg_score
                FROM hr_stage_evaluations e
                JOIN application_profiles p ON p.id = e.application_profile_id
                WHERE p.deleted_at IS NULL
                GROUP BY e.stage
                """, rs -> {
            String stage = rs.getString("stage");
            byStage.put(stage, new StageAverage(
                    stage,
                    rs.getLong("cnt"),
                    round1(rs.getBigDecimal("avg_score"))
            ));
        });

        List<StageAverage> stageAverages = STAGES.stream()
                .map(stage -> byStage.getOrDefault(stage, new StageAverage(stage, 0, null)))
                .toList();

        return jdbc.queryForObject("""
                SELECT
                  (SELECT count(*) FROM hr_stage_evaluations e
                   JOIN application_profiles p ON p.id = e.application_profile_id
                   WHERE p.deleted_at IS NULL) AS total_evaluations,
                  (SELECT count(DISTINCT e.application_profile_id) FROM hr_stage_evaluations e
                   JOIN application_profiles p ON p.id = e.application_profile_id
                   WHERE p.deleted_at IS NULL) AS evaluated_profiles,
                  (SELECT avg(e.score)::numeric(5,2) FROM hr_stage_evaluations e
                   JOIN application_profiles p ON p.id = e.application_profile_id
                   WHERE p.deleted_at IS NULL) AS overall_avg_score,
                  (SELECT count(*) FROM interview_configurations
                   WHERE system_preset_key IS NOT NULL) AS system_presets,
                  (SELECT count(*) FROM interview_configurations
                   WHERE system_preset_key IS NOT NULL AND is_custom_preset) AS custom_presets,
                  (SELECT count(*) FROM study_drill_templates t
                   JOIN users u ON u.id = t.owner_id
                   WHERE u.role = 'HR') AS hr_drills_total,
                  (SELECT count(*) FROM study_drill_templates t
                   JOIN users u ON u.id = t.owner_id
                   WHERE u.role = 'HR' AND t.published) AS hr_drills_published
                """, (rs, rowNum) -> new Summary(
                rs.getLong("total_evaluations"),
                rs.getLong("evaluated_profiles"),
                round1(rs.getBigDecimal("overall_avg_score")),
                stageAverages,
                rs.getLong("system_presets"),
                rs.getLong("custom_presets"),
                rs.getLong("hr_drills_total"),
                rs.getLong("hr_drills_published")
        ));
    }

    private static Double round1(BigDecimal value) {
        return value == null ? null : value.setScale(1, RoundingMode.HALF_UP).doubleValue();
    }

    private static Instant toInstant(Timestamp ts) {
        return ts == null ? null : ts.toInstant();
    }
}
