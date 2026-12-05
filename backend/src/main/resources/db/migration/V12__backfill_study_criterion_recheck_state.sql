UPDATE study_task_checklist_items item
SET recheck_state = 'STUDYING'
FROM study_tasks task
WHERE item.task_id = task.id
  AND task.status <> 'DONE'
  AND item.source_profile_criterion_id IS NOT NULL
  AND item.completed_at IS NULL
  AND item.recheck_state IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM study_task_checklist_items other
      WHERE other.task_id = item.task_id
        AND other.id <> item.id
        AND (other.source_profile_criterion_id IS NOT NULL OR other.recheck_state IS NOT NULL)
  )
  AND NOT EXISTS (
      SELECT 1 FROM interview_configurations configuration
      WHERE configuration.recheck_checklist_item_id = item.id
  );
