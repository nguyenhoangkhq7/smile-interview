-- V16: HR 4-stage AI evaluation (score + comment) and custom interview presets
-- Strictly 0 JSON/JSONB columns on base tables.

CREATE TABLE hr_stage_evaluations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    stage VARCHAR(32) NOT NULL CHECK (stage IN (
        'SKILL_EXTRACTION',
        'SKILL_GAP',
        'QUESTION_GENERATION',
        'INTERVIEW_PERFORMANCE'
    )),
    score SMALLINT NOT NULL CHECK (score BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '',
    reviewer_id UUID REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_hr_stage_evaluations_profile_stage UNIQUE (application_profile_id, stage)
);

CREATE INDEX idx_hr_stage_evaluations_reviewed_at
    ON hr_stage_evaluations(reviewed_at DESC, id DESC);
CREATE INDEX idx_hr_stage_evaluations_stage
    ON hr_stage_evaluations(stage, reviewed_at DESC);

-- Allow HR to create custom interview presets with a display label alongside built-in presets.
ALTER TABLE interview_configurations
    DROP CONSTRAINT interview_configurations_system_preset_key_check,
    ADD COLUMN preset_label VARCHAR(120),
    ADD COLUMN is_custom_preset BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT interview_configurations_system_preset_key_check CHECK (
        system_preset_key IS NULL
        OR system_preset_key ~ '^[a-z0-9][a-z0-9-]{1,39}$'
    ),
    ADD CONSTRAINT ck_interview_configurations_custom_preset CHECK (
        NOT is_custom_preset
        OR (system_preset_key IS NOT NULL AND preset_label IS NOT NULL AND btrim(preset_label) <> '')
    );
