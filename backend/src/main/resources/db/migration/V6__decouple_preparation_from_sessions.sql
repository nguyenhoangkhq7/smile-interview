-- Preparation (CV/JD upload + analysis) is anchored on application_profiles in DRAFT state instead of
-- on interview_sessions. Interview sessions are only created once a profile is activated.

ALTER TABLE application_profiles
    ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE'
        CONSTRAINT ck_application_profiles_status CHECK (status IN ('DRAFT', 'ACTIVE')),
    ADD COLUMN input_key VARCHAR(64),
    ADD COLUMN runtime_revision BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN analyzed_at TIMESTAMPTZ;

ALTER TABLE application_profiles ALTER COLUMN gap_report_json DROP NOT NULL;
ALTER TABLE application_profiles
    ADD CONSTRAINT ck_application_profiles_report_required
    CHECK (status = 'DRAFT' OR gap_report_json IS NOT NULL);

CREATE INDEX idx_application_profiles_user_status
    ON application_profiles(user_id, status, created_at DESC);

-- Standalone drafts that never started an interview are disposable: CV/JD rows stay, the user can re-upload.
-- (Cascades to session_analyses and skill_gap_jobs.)
DELETE FROM interview_sessions
WHERE application_profile_id IS NULL
  AND NOT (state_version > 0 AND public_json IS NOT NULL);

-- Re-anchor analysis jobs from sessions to profiles.
ALTER TABLE skill_gap_jobs ADD COLUMN application_profile_id UUID;

UPDATE skill_gap_jobs j
SET application_profile_id = s.application_profile_id
FROM interview_sessions s
WHERE s.id = j.session_id AND s.application_profile_id IS NOT NULL;

DELETE FROM skill_gap_jobs WHERE application_profile_id IS NULL;

ALTER TABLE skill_gap_jobs DROP CONSTRAINT fk_skill_gap_jobs_session;
ALTER TABLE skill_gap_jobs DROP COLUMN session_id;
ALTER TABLE skill_gap_jobs ALTER COLUMN application_profile_id SET NOT NULL;
ALTER TABLE skill_gap_jobs
    ADD CONSTRAINT fk_skill_gap_jobs_profile
    FOREIGN KEY (owner_id, application_profile_id)
    REFERENCES application_profiles(user_id, id) ON DELETE CASCADE;

CREATE UNIQUE INDEX skill_gap_active_input
    ON skill_gap_jobs(application_profile_id, owner_id, input_key)
    WHERE status IN ('PENDING', 'RUNNING');
CREATE INDEX idx_skill_gap_job_history
    ON skill_gap_jobs(application_profile_id, owner_id, input_key, created_at DESC, id DESC);

DROP TABLE session_analyses;
