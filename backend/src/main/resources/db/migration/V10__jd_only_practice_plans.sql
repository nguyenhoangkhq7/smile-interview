-- JD-only practice uses the existing study plan relationships and takes ownership from the JD.
ALTER TABLE application_profiles
    ALTER COLUMN resume_id DROP NOT NULL,
    DROP CONSTRAINT application_profiles_status_check,
    ADD CONSTRAINT application_profiles_status_check CHECK (status IN ('DRAFT', 'ACTIVE', 'PRACTICE')),
    ADD CONSTRAINT ck_application_profile_resume CHECK ((resume_id IS NULL) = (status = 'PRACTICE'));

CREATE FUNCTION job_description_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT user_id FROM job_descriptions WHERE id = target;
$$;

CREATE OR REPLACE FUNCTION application_profile_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT job_description_owner(jd_id) FROM application_profiles WHERE id = target;
$$;

CREATE OR REPLACE FUNCTION guard_application_profile_document_owners()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    cv_owner UUID;
    jd_owner UUID;
BEGIN
    SELECT user_id INTO jd_owner FROM job_descriptions WHERE id = NEW.jd_id FOR SHARE;
    IF NEW.resume_id IS NOT NULL THEN
        SELECT user_id INTO cv_owner FROM resumes WHERE id = NEW.resume_id FOR SHARE;
    END IF;
    IF jd_owner IS NULL OR (NEW.resume_id IS NOT NULL AND cv_owner IS DISTINCT FROM jd_owner) THEN
        RAISE EXCEPTION 'The application profile documents must belong to the same user'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND jd_owner IS DISTINCT FROM job_description_owner(OLD.jd_id) THEN
        RAISE EXCEPTION 'The owner of an application profile cannot be changed'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION delete_owned_profiles_with_user()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM application_profiles p USING job_descriptions j WHERE j.id = p.jd_id AND j.user_id = OLD.id;
    RETURN OLD;
END;
$$;

CREATE OR REPLACE FUNCTION require_profile_analysis_header()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM application_profiles
    WHERE id = NEW.application_profile_id AND (
        analysis_analyzed_at IS NOT NULL OR (status = 'PRACTICE' AND TG_TABLE_NAME = 'profile_skills')
    ) FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Analysis entries require a report on the profile'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;
