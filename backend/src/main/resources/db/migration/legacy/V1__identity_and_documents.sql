-- V1: Identity, Immutable Documents, and Managed Storage (4 tables)

CREATE TABLE managed_cv_objects (
    id UUID PRIMARY KEY,
    bucket TEXT NOT NULL,
    etag TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    retired_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ
);

CREATE INDEX idx_managed_cv_pending
    ON managed_cv_objects(bucket, created_at)
    WHERE etag IS NOT NULL AND deleted_at IS NULL;

CREATE FUNCTION managed_cv_id(locator TEXT)
RETURNS UUID LANGUAGE plpgsql IMMUTABLE STRICT PARALLEL SAFE AS $$
DECLARE
    normalized TEXT := lower(locator);
BEGIN
    IF strpos(normalized, '%') > 0 THEN
        SELECT string_agg(
            CASE WHEN token ~ '^%[0-9a-f]{2}$' THEN
                CASE WHEN get_byte(decode(substring(token FROM 2), 'hex'), 0) BETWEEN 32 AND 126
                     THEN lower(chr(get_byte(decode(substring(token FROM 2), 'hex'), 0)))
                     ELSE token END
            ELSE token END, '' ORDER BY pos)
        INTO normalized
        FROM regexp_matches(normalized, '(%[0-9a-f]{2}|[^%]+|%)', 'g') WITH ORDINALITY AS pieces(value, pos)
        CROSS JOIN LATERAL (SELECT value[1] AS token) part;
    END IF;
    RETURN substring(normalized FROM 'resumes/managed/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:[?#/]|$)')::uuid;
END;
$$;

CREATE FUNCTION guard_managed_cv_reference()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    target UUID := managed_cv_id(to_jsonb(NEW)->>TG_ARGV[0]);
    retired TIMESTAMPTZ;
BEGIN
    IF target IS NOT NULL THEN
        SELECT retired_at INTO retired FROM managed_cv_objects WHERE id = target FOR UPDATE;
        IF retired IS NOT NULL THEN
            RAISE EXCEPTION 'Managed CV is no longer available' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TABLE users (
    id UUID PRIMARY KEY,
    username VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL CHECK (role IN ('USER', 'CANDIDATE', 'ADMIN', 'HR')),
    phone_number VARCHAR(50),
    avatar_url VARCHAR(500),
    locked_at TIMESTAMPTZ,
    lock_reason VARCHAR(500),
    token_version BIGINT NOT NULL DEFAULT 0,
    row_version BIGINT NOT NULL DEFAULT 0,
    password_setup_digest VARCHAR(64),
    password_setup_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_users_password_setup_pair CHECK ((password_setup_digest IS NULL) = (password_setup_expires_at IS NULL))
);

CREATE INDEX idx_avatar_managed_cv ON users(managed_cv_id(avatar_url));
CREATE UNIQUE INDEX uq_user_password_setup_digest
    ON users(password_setup_digest)
    WHERE password_setup_digest IS NOT NULL;

CREATE TABLE resumes (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_name VARCHAR(255) NOT NULL,
    raw_text TEXT NOT NULL,
    file_url VARCHAR(500),
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_resumes_user_and_id UNIQUE (user_id, id)
);

CREATE UNIQUE INDEX uq_resumes_user_default ON resumes(user_id) WHERE is_default = TRUE;
CREATE INDEX idx_resumes_user_created ON resumes(user_id, created_at DESC);
CREATE INDEX idx_resume_managed_cv ON resumes(managed_cv_id(file_url));

CREATE FUNCTION resume_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT user_id FROM resumes WHERE id = target;
$$;

CREATE TABLE job_descriptions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    raw_text TEXT NOT NULL,
    file_url VARCHAR(500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_jds_user_and_id UNIQUE (user_id, id)
);

CREATE INDEX idx_jds_user_created ON job_descriptions(user_id, created_at DESC);
CREATE INDEX idx_jd_managed_cv ON job_descriptions(managed_cv_id(file_url));

CREATE TRIGGER guard_avatar_managed_cv
    BEFORE INSERT OR UPDATE OF avatar_url ON users
    FOR EACH ROW EXECUTE FUNCTION guard_managed_cv_reference('avatar_url');
CREATE TRIGGER guard_resume_managed_cv
    BEFORE INSERT OR UPDATE OF file_url ON resumes
    FOR EACH ROW EXECUTE FUNCTION guard_managed_cv_reference('file_url');
CREATE TRIGGER guard_jd_managed_cv
    BEFORE INSERT OR UPDATE OF file_url ON job_descriptions
    FOR EACH ROW EXECUTE FUNCTION guard_managed_cv_reference('file_url');

-- Seed default development ADMIN account.
INSERT INTO users (id, username, email, password_hash, role, created_at)
VALUES (
    'a1111111-1111-1111-1111-111111111111',
    'System Admin',
    'admin@smile.com',
    '$2a$10$8.UnVuG9HHgffUDAlk8qfOUVGkqRzgVymGe07xd00DMxs.AQubh4a',
    'ADMIN',
    clock_timestamp()
)
ON CONFLICT (email) DO NOTHING;
