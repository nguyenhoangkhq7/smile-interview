ALTER TABLE application_profiles ADD COLUMN activated_at TIMESTAMPTZ;

-- The first assessment attempt is created in the same transaction as profile activation.
UPDATE application_profiles p
SET activated_at = s.created_at
FROM interview_sessions s
WHERE p.status = 'ACTIVE'
  AND s.application_profile_id = p.id
  AND s.attempt_number = 1
  AND s.session_purpose = 'ASSESSMENT'
  AND s.created_at >= p.created_at;

CREATE FUNCTION record_application_profile_activation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'ACTIVE' AND NEW.activated_at IS NULL THEN
        IF TG_OP = 'INSERT' THEN
            NEW.activated_at := NEW.created_at;
        ELSIF OLD.status IS DISTINCT FROM NEW.status THEN
            NEW.activated_at := clock_timestamp();
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER application_profile_activation
    BEFORE INSERT OR UPDATE OF status ON application_profiles
    FOR EACH ROW EXECUTE FUNCTION record_application_profile_activation();

CREATE INDEX idx_application_profiles_activated_at ON application_profiles(activated_at)
    WHERE status = 'ACTIVE' AND deleted_at IS NULL AND activated_at IS NOT NULL;
