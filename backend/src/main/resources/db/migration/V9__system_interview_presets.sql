-- Keep the position presets so a position-specific value never becomes a system default implicitly.
CREATE TABLE system_interview_presets (
    preset_key VARCHAR(40) PRIMARY KEY
        CHECK (preset_key IN ('screening', 'coding', 'design', 'behavioral', 'full-mock')),
    config JSONB NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0)
);
