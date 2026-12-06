-- Keep the original checklist item ID on a drill even if the item is removed later.
ALTER TABLE study_drill_attempts ADD COLUMN criterion_item_id BIGINT;

DROP INDEX uq_drill_open;
CREATE UNIQUE INDEX uq_drill_open ON study_drill_attempts(task_id, skill, coalesce(criterion_item_id, 0))
    WHERE submitted_at IS NULL AND review <> 'REJECTED';
