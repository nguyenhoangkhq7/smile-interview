CREATE TABLE hr_interview_presets (
    position_key VARCHAR(40) NOT NULL,
    preset_key VARCHAR(40) NOT NULL,
    config JSONB NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    PRIMARY KEY (position_key, preset_key)
);
