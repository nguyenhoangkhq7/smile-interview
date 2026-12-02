CREATE FUNCTION enroll_profile_in_hr_queue() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO hr_submissions (profile_id, shared_at)
    VALUES (NEW.id, NEW.created_at)
    ON CONFLICT (profile_id) DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE TRIGGER auto_enroll_hr_profile
    AFTER INSERT ON application_profiles
    FOR EACH ROW EXECUTE FUNCTION enroll_profile_in_hr_queue();

INSERT INTO hr_submissions (profile_id, shared_at)
SELECT id, created_at FROM application_profiles
ON CONFLICT (profile_id) DO UPDATE SET withdrawn_at = NULL
WHERE hr_submissions.withdrawn_at IS NOT NULL;

CREATE INDEX idx_skill_gap_jobs_profile_latest
    ON skill_gap_jobs(application_profile_id, created_at DESC, id DESC);
