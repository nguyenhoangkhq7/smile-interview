-- Finish older verification tasks with a saved, fully checked checklist.
SET LOCAL lock_timeout = '5s';
LOCK TABLE study_plans, study_tasks, study_task_checklist_items IN SHARE ROW EXCLUSIVE MODE;

WITH RECURSIVE checklist_ready AS (
    SELECT task.id, task.plan_id
    FROM study_tasks AS task
    JOIN study_plans AS plan ON plan.id = task.plan_id
    JOIN study_task_checklist_items AS item ON item.task_id = task.id
    WHERE plan.status = 'ACTIVE' AND task.status IN ('TODO', 'IN_PROGRESS')
    GROUP BY task.id, task.plan_id
    HAVING bool_and(item.is_completed) AND bool_or(item.source_criterion_id IS NOT NULL)
), descendants(root_id, task_id, plan_id) AS (
    SELECT ready.id, child.id, child.plan_id
    FROM checklist_ready AS ready
    JOIN study_tasks AS child ON child.plan_id = ready.plan_id AND child.parent_task_id = ready.id
    UNION
    SELECT branch.root_id, child.id, child.plan_id
    FROM descendants AS branch
    JOIN study_tasks AS child ON child.plan_id = branch.plan_id AND child.parent_task_id = branch.task_id
), eligible AS (
    SELECT ready.id, ready.plan_id
    FROM checklist_ready AS ready
    WHERE NOT EXISTS (
        SELECT 1
        FROM descendants AS branch
        JOIN study_tasks AS child ON child.id = branch.task_id
        LEFT JOIN checklist_ready AS ready_child ON ready_child.id = child.id
        WHERE branch.root_id = ready.id
          AND (branch.task_id = ready.id OR (child.status <> 'DONE' AND ready_child.id IS NULL))
    )
)
UPDATE study_tasks AS task
SET status = 'DONE', completed_at = statement_timestamp(), updated_at = statement_timestamp()
FROM eligible
WHERE task.plan_id = eligible.plan_id AND task.id = eligible.id;
