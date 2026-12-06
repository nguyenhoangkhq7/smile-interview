-- V17: Remove HR role/workflows and Study Drills; retain Interview Presets for Admin.
-- Strictly 0 JSON/JSONB columns on base tables.

-- 1. Migrate legacy HR and CANDIDATE accounts to USER and revoke active HR JWTs
UPDATE users
SET role = 'USER',
    token_version = token_version + 1
WHERE role = 'HR';

UPDATE users
SET role = 'USER'
WHERE role = 'CANDIDATE';

ALTER TABLE users
    DROP CONSTRAINT IF EXISTS users_role_check,
    ADD CONSTRAINT users_role_check CHECK (role IN ('USER', 'ADMIN'));

-- 2. Drop Study Drills triggers, functions, circular FK, and tables
DROP TRIGGER IF EXISTS drill_question_selection_requires_submit ON study_drill_questions;
DROP TRIGGER IF EXISTS drill_attempt_retains_submission ON study_drill_attempts;

DROP FUNCTION IF EXISTS check_drill_question_selection_submitted();
DROP FUNCTION IF EXISTS store_study_drill_exercise(UUID, JSONB);
DROP FUNCTION IF EXISTS store_study_drill_answer(UUID, JSONB);
DROP FUNCTION IF EXISTS read_study_drill_exercise(UUID);
DROP FUNCTION IF EXISTS read_study_drill_answer(UUID);

ALTER TABLE IF EXISTS study_drill_questions
    DROP CONSTRAINT IF EXISTS fk_study_drill_question_selected_option;

DROP TABLE IF EXISTS study_drill_checklist;
DROP TABLE IF EXISTS study_drill_options;
DROP TABLE IF EXISTS study_drill_questions;
DROP TABLE IF EXISTS study_drill_attempts;
DROP TABLE IF EXISTS study_drill_templates;

-- 3. Drop HR tables, functions, index, and HR-only columns on profiles/skills
DROP TABLE IF EXISTS hr_stage_evaluations;

DROP FUNCTION IF EXISTS save_hr_submission_rules(UUID, JSONB, BOOLEAN);
DROP FUNCTION IF EXISTS replace_hr_submission_rules(UUID, TEXT, JSONB);
DROP FUNCTION IF EXISTS read_hr_submission_rules(UUID, TEXT);

DROP TABLE IF EXISTS hr_submission_rules;

DROP INDEX IF EXISTS idx_application_profiles_hr_queue;

ALTER TABLE application_profiles
    DROP CONSTRAINT IF EXISTS application_profiles_hr_decision_check,
    DROP COLUMN IF EXISTS hr_shared_at,
    DROP COLUMN IF EXISTS hr_withdrawn_at,
    DROP COLUMN IF EXISTS hr_assignee_id,
    DROP COLUMN IF EXISTS hr_assigned_by,
    DROP COLUMN IF EXISTS hr_assigned_at,
    DROP COLUMN IF EXISTS hr_decision,
    DROP COLUMN IF EXISTS hr_decision_reason,
    DROP COLUMN IF EXISTS hr_decided_by,
    DROP COLUMN IF EXISTS hr_decided_at,
    DROP COLUMN IF EXISTS hr_criteria_revision,
    DROP COLUMN IF EXISTS hr_applied_version;

ALTER TABLE profile_skills
    DROP CONSTRAINT IF EXISTS ck_profile_skills_hr_review,
    DROP CONSTRAINT IF EXISTS profile_skills_hr_finding_check,
    DROP COLUMN IF EXISTS hr_finding,
    DROP COLUMN IF EXISTS hr_reviewed_by,
    DROP COLUMN IF EXISTS hr_reviewed_at;

-- 4. Clean up retired Study Drill audit log rows (cascades to changes & payloads)
DELETE FROM admin_audit_log WHERE action = 'MANAGE_STUDY_DRILL';
