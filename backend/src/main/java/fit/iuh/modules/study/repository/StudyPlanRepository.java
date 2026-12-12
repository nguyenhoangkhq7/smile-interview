package fit.iuh.modules.study.repository;

import fit.iuh.modules.study.dto.StudyPlanDtos.Attachment;
import fit.iuh.modules.study.dto.StudyPlanDtos.ChecklistInput;
import fit.iuh.modules.study.dto.StudyPlanDtos.PlanInput;
import fit.iuh.modules.study.dto.StudyPlanDtos.PlanTotals;
import fit.iuh.modules.study.dto.StudyPlanDtos.ResourceInput;
import fit.iuh.modules.study.dto.StudyPlanDtos.TaskInput;
import fit.iuh.modules.study.entity.StudyPlan;
import fit.iuh.modules.study.entity.StudyTask;
import fit.iuh.modules.study.entity.StudyTaskChecklistItem;
import fit.iuh.modules.study.entity.StudyTaskChecklistItem.RecheckState;
import fit.iuh.modules.study.entity.StudyTaskResource;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

@Repository
@RequiredArgsConstructor
public class StudyPlanRepository {
    private static final String RESOURCE_FIELDS = "id, task_id, title, url, file_name, created_at";
    private static final String INTERVIEW_TASK = """
            (related.source_profile_skill_id IS NOT NULL OR related.source_profile_objective_id IS NOT NULL
             OR related.source_session_id IS NOT NULL OR EXISTS (
                 SELECT 1 FROM study_task_checklist_items item WHERE item.task_id = related.id
                     AND (item.source_profile_criterion_id IS NOT NULL OR item.recheck_state IS NOT NULL)
             ))
            """;
    private static final String TASK_SELECT = """
            SELECT t.id, t.plan_id,
                   COALESCE(t.skill_code, ps.skill_code) AS skill_id,
                   t.title, t.notes, t.status, t.sort_order,
                   t.completed_at, t.created_at, t.updated_at,
                   CASE WHEN t.parent_task_id IS NOT NULL AND NOT EXISTS (
                       SELECT 1 FROM study_tasks related
                       WHERE related.id IN (t.id, t.parent_task_id) AND %s
                   ) THEN t.parent_task_id END AS parent_task_id,
                   ps.skill_code AS gap_source_skill_id,
                   t.source_session_id::text AS gap_source_session_id,
                   s.attempt_number AS gap_source_attempt_number,
                   po.objective_code AS gap_source_objective_id
            FROM study_tasks t
            LEFT JOIN profile_skills ps ON ps.id = t.source_profile_skill_id
            LEFT JOIN profile_objectives po ON po.id = t.source_profile_objective_id
            LEFT JOIN interview_sessions s ON s.id = t.source_session_id
            """.formatted(INTERVIEW_TASK);
    private static final String CHECKLIST_SELECT = """
            SELECT c.id, c.task_id, c.content, (c.completed_at IS NOT NULL) AS is_completed, c.sort_order,
                   c.completed_at, c.created_at, c.updated_at, c.recheck_state,
                   pc.criterion_code AS source_criterion_id,
                   c.source_session_id::text AS source_session_id,
                   s.attempt_number AS source_attempt_number
            FROM study_task_checklist_items c
            LEFT JOIN profile_criteria pc ON pc.id = c.source_profile_criterion_id
            LEFT JOIN interview_sessions s ON s.id = c.source_session_id
            """;

    private static final RowMapper<StudyPlan> PLAN_ROW = (rs, rowNum) -> new StudyPlan(
            rs.getLong("id"),
            rs.getObject("application_profile_id", UUID.class),
            rs.getObject("source_session_id", UUID.class),
            rs.getString("title"),
            rs.getString("description"),
            rs.getBigDecimal("target_completion_percent"),
            rs.getObject("target_date", LocalDate.class),
            rs.getString("status"),
            instant(rs, "created_at"),
            instant(rs, "updated_at")
    );

    private static final RowMapper<StudyTask> TASK_ROW = (rs, rowNum) -> new StudyTask(
            rs.getLong("id"),
            rs.getLong("plan_id"),
            rs.getString("skill_id"),
            rs.getString("title"),
            rs.getString("notes"),
            rs.getString("status"),
            rs.getInt("sort_order"),
            instant(rs, "completed_at"),
            instant(rs, "created_at"),
            instant(rs, "updated_at"),
            rs.getObject("parent_task_id", Long.class),
            rs.getString("gap_source_skill_id"),
            rs.getString("gap_source_session_id"),
            rs.getObject("gap_source_attempt_number", Integer.class),
            rs.getString("gap_source_objective_id")
    );

    private static final RowMapper<StudyTaskChecklistItem> CHECKLIST_ROW = (rs, rowNum) -> new StudyTaskChecklistItem(
            rs.getLong("id"),
            rs.getLong("task_id"),
            rs.getString("content"),
            rs.getBoolean("is_completed"),
            rs.getInt("sort_order"),
            instant(rs, "completed_at"),
            instant(rs, "created_at"),
            instant(rs, "updated_at"),
            rs.getString("source_criterion_id"),
            rs.getString("source_session_id"),
            rs.getObject("source_attempt_number", Integer.class),
            rs.getString("recheck_state") == null ? null : RecheckState.valueOf(rs.getString("recheck_state"))
    );

    private static final RowMapper<StudyTaskResource> RESOURCE_ROW = (rs, rowNum) -> new StudyTaskResource(
            rs.getLong("id"),
            rs.getLong("task_id"),
            rs.getString("title"),
            rs.getString("url"),
            rs.getString("file_name"),
            instant(rs, "created_at")
    );

    private final JdbcClient jdbc;

    public Optional<StudyPlan> findActive(UUID profileId) {
        return jdbc.sql("SELECT * FROM study_plans WHERE application_profile_id = :profile AND status = 'ACTIVE'")
                .param("profile", profileId).query(PLAN_ROW).optional();
    }

    public List<PlanTotals> totalsForUser(UUID userId) {
        return jdbc.sql("""
                SELECT p.application_profile_id, count(t.id) FILTER (WHERE t.status = 'DONE') AS done,
                    count(t.id) AS total, p.target_completion_percent
                FROM study_plans p JOIN application_profiles a ON a.id = p.application_profile_id
                LEFT JOIN study_tasks t ON t.plan_id = p.id
                WHERE job_description_owner(a.jd_id) = :user AND a.deleted_at IS NULL AND p.status = 'ACTIVE'
                GROUP BY p.id
                """).param("user", userId).query(PlanTotals.class).list();
    }

    public StudyPlan createPlan(UUID profileId, String title) {
        return jdbc.sql("INSERT INTO study_plans (application_profile_id, title) VALUES (:profile, :title) RETURNING *")
                .param("profile", profileId).param("title", title).query(PLAN_ROW).single();
    }

    public StudyPlan updatePlan(long planId, PlanInput input) {
        return jdbc.sql("""
                UPDATE study_plans SET title = :title, description = :description, target_date = :targetDate,
                    target_completion_percent = :target, source_session_id = :source, updated_at = clock_timestamp()
                WHERE id = :id RETURNING *
                """).param("title", input.title().strip()).param("description", input.description())
                .param("targetDate", input.targetDate()).param("target", input.targetCompletionPercent())
                .param("source", input.sourceSessionId()).param("id", planId).query(PLAN_ROW).single();
    }

    public List<StudyTask> tasks(long planId) {
        return jdbc.sql(TASK_SELECT + "WHERE t.plan_id = :plan ORDER BY t.sort_order, t.id")
                .param("plan", planId).query(TASK_ROW).list();
    }

    public Optional<StudyTask> findTask(long planId, long taskId) {
        return jdbc.sql(TASK_SELECT + "WHERE t.plan_id = :plan AND t.id = :task")
                .param("plan", planId).param("task", taskId).query(TASK_ROW).optional();
    }

    public List<StudyTaskChecklistItem> checklist(long planId) {
        return jdbc.sql(CHECKLIST_SELECT + "JOIN study_tasks t ON t.id = c.task_id WHERE t.plan_id = :plan ORDER BY c.sort_order, c.id")
                .param("plan", planId).query(CHECKLIST_ROW).list();
    }

    public Optional<StudyTaskChecklistItem> findChecklistItem(long taskId, long itemId) {
        return jdbc.sql(CHECKLIST_SELECT + "WHERE c.task_id = :task AND c.id = :id")
                .param("task", taskId).param("id", itemId).query(CHECKLIST_ROW).optional();
    }

    public List<StudyTaskResource> resources(long planId) {
        return jdbc.sql("""
                SELECT r.id, r.task_id, r.title, r.url, r.file_name, r.created_at
                FROM study_task_resources r JOIN study_tasks t ON t.id = r.task_id
                WHERE t.plan_id = :plan ORDER BY r.id
                """).param("plan", planId).query(RESOURCE_ROW).list();
    }

    public boolean hasTask(long planId, long taskId) {
        return jdbc.sql("SELECT EXISTS(SELECT 1 FROM study_tasks WHERE plan_id = :plan AND id = :task)")
                .param("plan", planId).param("task", taskId).query(Boolean.class).single();
    }

    public boolean isRecheckRunning(long itemId) {
        return jdbc.sql("""
                SELECT EXISTS (
                    SELECT 1 FROM interview_configurations c
                    JOIN interview_sessions s ON s.id = c.session_id
                    WHERE c.recheck_checklist_item_id = :item AND s.status = 'IN_PROGRESS'
                )
                """).param("item", itemId).query(Boolean.class).single();
    }

    public boolean isInterviewTask(long taskId) {
        return jdbc.sql("""
                SELECT EXISTS (SELECT 1 FROM study_tasks related WHERE related.id = :task AND %s)
                """.formatted(INTERVIEW_TASK)).param("task", taskId).query(Boolean.class).single();
    }

    public boolean wouldCreateTaskCycle(long taskId, long parentTaskId) {
        return jdbc.sql("""
                WITH RECURSIVE ancestors(id) AS (
                    SELECT CAST(:parent AS bigint)
                    UNION
                    SELECT t.parent_task_id FROM study_tasks t JOIN ancestors a ON a.id = t.id
                    WHERE t.parent_task_id IS NOT NULL
                )
                SELECT EXISTS (SELECT 1 FROM ancestors WHERE id = :task)
                """).param("parent", parentTaskId).param("task", taskId).query(Boolean.class).single();
    }

    public StudyTask createTask(long planId, TaskInput input, Long parentTaskId,
                                UUID sourceProfileSkillId, UUID sourceProfileObjectiveId, UUID sourceSessionId) {
        long taskId = taskFields("""
                INSERT INTO study_tasks (plan_id, parent_task_id, title, skill_code, notes, status, sort_order, completed_at,
                    source_profile_skill_id, source_profile_objective_id, source_session_id)
                VALUES (:plan, :parent, :title, :skill, :notes, :status, :sort,
                    CASE WHEN :status = 'DONE' THEN clock_timestamp() END,
                    :sourceSkill, :sourceObjective, :sourceSession)
                RETURNING id
                """, input).param("plan", planId).param("parent", parentTaskId)
                .param("sourceSkill", sourceProfileSkillId)
                .param("sourceObjective", sourceProfileObjectiveId)
                .param("sourceSession", sourceSessionId)
                .query(Long.class).single();
        return findTask(planId, taskId).orElseThrow();
    }

    public Optional<StudyTask> updateTask(long planId, long taskId, TaskInput input) {
        int updated = taskFields("""
                UPDATE study_tasks SET title = :title, skill_code = :skill, notes = :notes, status = :status,
                    sort_order = :sort, updated_at = clock_timestamp(),
                    completed_at = CASE WHEN :status = 'DONE' THEN COALESCE(completed_at, clock_timestamp()) END
                WHERE plan_id = :plan AND id = :task
                """, input).param("plan", planId).param("task", taskId).update();
        return updated == 1 ? findTask(planId, taskId) : Optional.empty();
    }

    public boolean updateTaskParent(long planId, long taskId, Long parentTaskId, String status) {
        return jdbc.sql("""
                UPDATE study_tasks SET parent_task_id = :parent,
                    status = COALESCE(:status, status), updated_at = clock_timestamp(),
                    completed_at = CASE WHEN :status = 'DONE' THEN COALESCE(completed_at, clock_timestamp())
                                        WHEN :status IN ('TODO', 'IN_PROGRESS') THEN NULL ELSE completed_at END
                WHERE plan_id = :plan AND id = :task
                """)
                .param("parent", parentTaskId).param("status", status).param("plan", planId).param("task", taskId).update() == 1;
    }

    private JdbcClient.StatementSpec taskFields(String sql, TaskInput input) {
        return jdbc.sql(sql).param("title", input.title().strip()).param("skill", input.skillId())
                .param("notes", input.notes()).param("status", input.status())
                .param("sort", Objects.requireNonNullElse(input.sortOrder(), 0));
    }

    public void moveTask(long planId, long taskId, String status, int sortOrder) {
        jdbc.sql("""
                UPDATE study_tasks SET status = :status, sort_order = :sort, updated_at = clock_timestamp(),
                    completed_at = CASE WHEN :status = 'DONE' THEN COALESCE(completed_at, clock_timestamp()) END
                WHERE plan_id = :plan AND id = :task
                """).param("plan", planId).param("task", taskId).param("status", status).param("sort", sortOrder).update();
    }

    public boolean deleteTask(long planId, long taskId) {
        return jdbc.sql("DELETE FROM study_tasks WHERE plan_id = :plan AND id = :task")
                .param("plan", planId).param("task", taskId).update() == 1;
    }

    public List<StudyTaskChecklistItem> checklistForCriterion(long planId, UUID criterionId) {
        return jdbc.sql(CHECKLIST_SELECT + """
                JOIN study_tasks t ON t.id = c.task_id
                WHERE t.plan_id = :plan AND c.source_profile_criterion_id = :criterion
                """).param("plan", planId).param("criterion", criterionId).query(CHECKLIST_ROW).list();
    }

    public StudyTaskChecklistItem createChecklistItem(long taskId, ChecklistInput input,
                                                      UUID sourceProfileCriterionId, UUID sourceSessionId) {
        long itemId = checklistFields("""
                INSERT INTO study_task_checklist_items (task_id, content, sort_order, completed_at,
                    source_profile_criterion_id, source_session_id, recheck_state)
                VALUES (:task, :content, :sort, CASE WHEN :completed AND CAST(:criterion AS uuid) IS NULL THEN clock_timestamp() END,
                    :criterion, :session, CASE WHEN CAST(:criterion AS uuid) IS NOT NULL THEN 'STUDYING' END)
                RETURNING id
                """, taskId, input)
                .param("criterion", sourceProfileCriterionId)
                .param("session", sourceSessionId)
                .query(Long.class).single();
        return findChecklistItem(taskId, itemId).orElseThrow();
    }

    public Optional<StudyTaskChecklistItem> updateChecklistItem(long taskId, long itemId, ChecklistInput input) {
        int updated = checklistFields("""
                UPDATE study_task_checklist_items SET content = :content,
                    sort_order = :sort, updated_at = clock_timestamp(),
                    completed_at = CASE WHEN recheck_state IS NOT NULL THEN completed_at
                        WHEN :completed THEN COALESCE(completed_at, clock_timestamp()) END
                WHERE task_id = :task AND id = :id
                """, taskId, input).param("id", itemId).update();
        return updated == 1 ? findChecklistItem(taskId, itemId) : Optional.empty();
    }

    public Optional<StudyTaskChecklistItem> completeChecklistItem(long taskId, long itemId) {
        int updated = jdbc.sql("""
                UPDATE study_task_checklist_items
                SET updated_at = CASE WHEN completed_at IS NOT NULL THEN updated_at ELSE clock_timestamp() END,
                    completed_at = COALESCE(completed_at, clock_timestamp()),
                    recheck_state = CASE WHEN recheck_state IS NOT NULL THEN 'VERIFIED' END
                WHERE task_id = :task AND id = :id AND source_profile_criterion_id IS NOT NULL
                """).param("task", taskId).param("id", itemId).update();
        return updated == 1 ? findChecklistItem(taskId, itemId) : Optional.empty();
    }

    public void setRecheckState(long taskId, long itemId, RecheckState state) {
        jdbc.sql("""
                UPDATE study_task_checklist_items SET recheck_state = :state, updated_at = clock_timestamp()
                WHERE task_id = :task AND id = :id AND recheck_state IS NOT NULL
                """).param("state", state.name()).param("task", taskId).param("id", itemId).update();
    }

    private JdbcClient.StatementSpec checklistFields(String sql, long taskId, ChecklistInput input) {
        return jdbc.sql(sql).param("task", taskId).param("content", input.content().strip())
                .param("completed", Boolean.TRUE.equals(input.isCompleted()))
                .param("sort", Objects.requireNonNullElse(input.sortOrder(), 0));
    }

    public boolean deleteChecklistItem(long taskId, long itemId) {
        return jdbc.sql("DELETE FROM study_task_checklist_items WHERE task_id = :task AND id = :id")
                .param("task", taskId).param("id", itemId).update() == 1;
    }

    public StudyTaskResource createResource(long taskId, String title, String url, String fileName, byte[] fileData) {
        return jdbc.sql("""
                INSERT INTO study_task_resources (task_id, title, url, file_name, file_data)
                VALUES (:task, :title, :url, :fileName, :fileData)
                RETURNING
                """ + RESOURCE_FIELDS).param("task", taskId).param("title", title).param("url", url)
                .param("fileName", fileName).param("fileData", fileData).query(RESOURCE_ROW).single();
    }

    public Optional<StudyTaskResource> updateLink(long taskId, long resourceId, ResourceInput input) {
        return jdbc.sql("""
                UPDATE study_task_resources SET title = :title, url = :url
                WHERE task_id = :task AND id = :id AND url IS NOT NULL RETURNING
                """ + RESOURCE_FIELDS).param("task", taskId).param("id", resourceId)
                .param("title", input.title().strip()).param("url", input.url().strip()).query(RESOURCE_ROW).optional();
    }

    public boolean deleteResource(long taskId, long resourceId) {
        return jdbc.sql("DELETE FROM study_task_resources WHERE task_id = :task AND id = :id")
                .param("task", taskId).param("id", resourceId).update() == 1;
    }

    public Optional<Attachment> attachment(long planId, long taskId, long resourceId) {
        return jdbc.sql("""
                SELECT r.file_name, r.file_data FROM study_task_resources r JOIN study_tasks t ON t.id = r.task_id
                WHERE t.plan_id = :plan AND r.task_id = :task AND r.id = :id AND r.file_data IS NOT NULL
                """).param("plan", planId).param("task", taskId).param("id", resourceId).query(Attachment.class).optional();
    }

    private static Instant instant(ResultSet rs, String column) throws SQLException {
        OffsetDateTime value = rs.getObject(column, OffsetDateTime.class);
        return value == null ? null : value.toInstant();
    }
}
