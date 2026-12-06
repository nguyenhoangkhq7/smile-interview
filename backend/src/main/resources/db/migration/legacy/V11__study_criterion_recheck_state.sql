ALTER TABLE study_task_checklist_items
    ADD COLUMN recheck_state VARCHAR(16),
    ADD CONSTRAINT ck_study_checklist_recheck_state CHECK (
        recheck_state IN ('STUDYING', 'READY', 'FOLLOW_UP', 'VERIFIED')
    );

CREATE UNIQUE INDEX uq_study_checklist_recheck_task
    ON study_task_checklist_items(task_id) WHERE recheck_state IS NOT NULL;
