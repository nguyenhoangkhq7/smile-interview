-- PostgreSQL 17 schema and seed data at version 19 for new databases.

-- Identity, documents, and managed storage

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
    role VARCHAR(32) NOT NULL CHECK (role IN ('USER', 'ADMIN')),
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

-- Application profiles, CV/JD analysis, and rubrics

CREATE TABLE application_profiles (
    id UUID PRIMARY KEY,
    resume_id UUID REFERENCES resumes(id),
    jd_id UUID NOT NULL REFERENCES job_descriptions(id),
    title VARCHAR(200) NOT NULL,
    company VARCHAR(200),
    role_title VARCHAR(255) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('DRAFT', 'ACTIVE', 'PRACTICE')),
    blueprint_has_objectives BOOLEAN,
    analysis_matching_score NUMERIC(5,4) CHECK (analysis_matching_score BETWEEN 0 AND 1),
    analysis_degraded BOOLEAN,
    analysis_scoring_method VARCHAR(32) CHECK (analysis_scoring_method IN ('GNN', 'WEIGHTED_COVERAGE')),
    analysis_scoring_weight_total NUMERIC(10,4) CHECK (analysis_scoring_weight_total >= 0),
    analysis_scoring_weighted_coverage NUMERIC(10,4) CHECK (analysis_scoring_weighted_coverage >= 0),
    analysis_eligibility_state VARCHAR(32) CHECK (analysis_eligibility_state IN ('complete', 'partial', 'unavailable')),
    analysis_input_key VARCHAR(64),
    analysis_runtime_revision BIGINT,
    analysis_analyzed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    deleted_at TIMESTAMPTZ,
    blueprint_revision INTEGER NOT NULL DEFAULT 0 CHECK (blueprint_revision >= 0),
    activated_at TIMESTAMPTZ,
    CONSTRAINT ck_application_profile_resume CHECK ((resume_id IS NULL) = (status = 'PRACTICE')),
    CONSTRAINT ck_application_profile_analysis_header CHECK (
        (analysis_analyzed_at IS NULL AND num_nonnulls(
            analysis_matching_score, analysis_degraded, analysis_scoring_method,
            analysis_scoring_weight_total, analysis_scoring_weighted_coverage,
            analysis_eligibility_state, analysis_input_key, analysis_runtime_revision
        ) = 0)
        OR (analysis_analyzed_at IS NOT NULL AND analysis_degraded IS NOT NULL AND analysis_runtime_revision IS NOT NULL)
    )
);

CREATE INDEX idx_application_profiles_resume ON application_profiles(resume_id);
CREATE INDEX idx_application_profiles_jd ON application_profiles(jd_id);
CREATE INDEX idx_application_profiles_resume_status ON application_profiles(resume_id, status, created_at DESC);
CREATE INDEX idx_application_profiles_deleted_at ON application_profiles(deleted_at) WHERE deleted_at IS NOT NULL;
CREATE INDEX idx_application_profiles_analysis_analyzed_at
    ON application_profiles(analysis_analyzed_at) WHERE analysis_analyzed_at IS NOT NULL;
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

CREATE FUNCTION job_description_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT user_id FROM job_descriptions WHERE id = target;
$$;

CREATE FUNCTION application_profile_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT job_description_owner(jd_id) FROM application_profiles WHERE id = target;
$$;

CREATE FUNCTION guard_application_profile_document_owners()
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

CREATE FUNCTION guard_linked_document_owner_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.user_id IS DISTINCT FROM OLD.user_id AND (
        (TG_TABLE_NAME = 'resumes' AND EXISTS (SELECT 1 FROM application_profiles WHERE resume_id = OLD.id))
        OR (TG_TABLE_NAME = 'job_descriptions' AND EXISTS (SELECT 1 FROM application_profiles WHERE jd_id = OLD.id))
    ) THEN
        RAISE EXCEPTION 'An application profile still references this document'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION delete_owned_profiles_with_user()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM application_profiles p USING job_descriptions j WHERE j.id = p.jd_id AND j.user_id = OLD.id;
    RETURN OLD;
END;
$$;

CREATE TRIGGER guard_application_profile_document_owners
    BEFORE INSERT OR UPDATE OF resume_id, jd_id ON application_profiles
    FOR EACH ROW EXECUTE FUNCTION guard_application_profile_document_owners();
CREATE TRIGGER guard_linked_resume_owner_change
    BEFORE UPDATE OF user_id ON resumes
    FOR EACH ROW EXECUTE FUNCTION guard_linked_document_owner_change();
CREATE TRIGGER guard_linked_jd_owner_change
    BEFORE UPDATE OF user_id ON job_descriptions
    FOR EACH ROW EXECUTE FUNCTION guard_linked_document_owner_change();
CREATE TRIGGER delete_owned_profiles_with_user
    BEFORE DELETE ON users
    FOR EACH ROW EXECUTE FUNCTION delete_owned_profiles_with_user();

CREATE TABLE profile_cv_skills (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    skill_code VARCHAR(128) NOT NULL,
    skill_name VARCHAR(255),
    skill_type VARCHAR(32) NOT NULL DEFAULT 'explicit' CHECK (skill_type IN ('explicit', 'implicit')),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT uq_profile_cv_skills_profile_code UNIQUE (application_profile_id, skill_code),
    CONSTRAINT uq_profile_cv_skills_profile_id UNIQUE (application_profile_id, id)
);

CREATE INDEX idx_profile_cv_skills_profile_order ON profile_cv_skills(application_profile_id, sort_order, id);

CREATE TABLE profile_eligibility_conditions (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    condition_code VARCHAR(64) NOT NULL,
    condition_type VARCHAR(32) NOT NULL CHECK (condition_type IN ('education', 'gpa', 'experience', 'manual')),
    priority VARCHAR(32) NOT NULL CHECK (priority IN ('required', 'preferred', 'unspecified')),
    jd_quote TEXT NOT NULL,
    status VARCHAR(32) NOT NULL CHECK (status IN ('met', 'not_met', 'insufficient_evidence')),
    reason TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT uq_profile_eligibility_profile_code UNIQUE (application_profile_id, condition_code)
);

CREATE INDEX idx_profile_eligibility_profile_order
    ON profile_eligibility_conditions(application_profile_id, sort_order, id);

CREATE TABLE profile_skills (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    skill_code VARCHAR(128) NOT NULL,
    skill_name VARCHAR(255) NOT NULL,
    semantic_alignment VARCHAR(32) NOT NULL DEFAULT 'MISSING'
        CHECK (semantic_alignment IN ('MATCH', 'PARTIAL', 'MISSING')),
    required_proficiency NUMERIC(4,2),
    importance_weight NUMERIC(5,4) NOT NULL DEFAULT 0.5000 CHECK (importance_weight BETWEEN 0 AND 1),
    priority NUMERIC(8,4),
    context_job TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    matched_cv_skill_id UUID,
    jd_task_coverage VARCHAR(32) CHECK (jd_task_coverage IS NULL OR jd_task_coverage IN ('VERIFIED', 'INCOMPLETE')),
    estimated_proficiency NUMERIC(6,4),
    semantic_similarity NUMERIC(6,4),
    transfer_score NUMERIC(6,4),
    gap_magnitude NUMERIC(6,4),
    coverage_score NUMERIC(6,4),
    CONSTRAINT uq_profile_skills_profile_code UNIQUE (application_profile_id, skill_code),
    CONSTRAINT fk_profile_skills_matched_cv_profile
        FOREIGN KEY (application_profile_id, matched_cv_skill_id)
        REFERENCES profile_cv_skills(application_profile_id, id) ON DELETE SET NULL (matched_cv_skill_id)
);

CREATE INDEX idx_profile_skills_profile_order ON profile_skills(application_profile_id, sort_order, id);
CREATE INDEX idx_profile_skills_alignment ON profile_skills(semantic_alignment, skill_code);
CREATE INDEX idx_profile_skills_matched_cv_skill ON profile_skills(matched_cv_skill_id)
    WHERE matched_cv_skill_id IS NOT NULL;

CREATE TABLE profile_skill_tasks (
    id UUID PRIMARY KEY,
    profile_skill_id UUID NOT NULL REFERENCES profile_skills(id) ON DELETE CASCADE,
    task_code VARCHAR(128) NOT NULL DEFAULT '',
    required_level NUMERIC(4,2) CHECK (required_level IS NULL OR required_level BETWEEN 1 AND 5),
    requirement_kind VARCHAR(32) NOT NULL DEFAULT 'UNSPECIFIED'
        CHECK (requirement_kind IN ('REQUIRED', 'OPTIONAL', 'UNSPECIFIED')),
    level_basis VARCHAR(32) NOT NULL DEFAULT 'INFERRED'
        CHECK (level_basis IN ('EXPLICIT', 'INFERRED', 'FALLBACK')),
    source_start INTEGER CHECK (source_start IS NULL OR source_start >= 0),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    cv_review_status VARCHAR(32) CHECK (cv_review_status IS NULL OR cv_review_status IN (
        'SUPPORTED', 'PARTIAL', 'NEEDS_VERIFICATION', 'UNAVAILABLE'
    ))
);

CREATE INDEX idx_profile_skill_tasks_skill_order ON profile_skill_tasks(profile_skill_id, sort_order, id);

CREATE TABLE profile_skill_task_cv_findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    skill_task_id UUID NOT NULL REFERENCES profile_skill_tasks(id) ON DELETE CASCADE,
    finding_kind VARCHAR(16) NOT NULL CHECK (finding_kind IN ('DEMONSTRATED', 'LIMITATION')),
    statement TEXT NOT NULL,
    cv_quote TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0)
);

CREATE INDEX idx_profile_skill_task_cv_findings_task
    ON profile_skill_task_cv_findings(skill_task_id, sort_order, id);

CREATE FUNCTION require_profile_analysis_header()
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

CREATE FUNCTION guard_profile_analysis_header_removal()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM profile_skills WHERE application_profile_id = NEW.id)
        OR EXISTS (SELECT 1 FROM profile_cv_skills WHERE application_profile_id = NEW.id)
        OR EXISTS (SELECT 1 FROM profile_eligibility_conditions WHERE application_profile_id = NEW.id) THEN
        RAISE EXCEPTION 'Delete the analysis entries before clearing the report on the profile'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER require_profile_analysis_header
    BEFORE INSERT OR UPDATE OF application_profile_id ON profile_skills
    FOR EACH ROW EXECUTE FUNCTION require_profile_analysis_header();
CREATE TRIGGER require_profile_analysis_header
    BEFORE INSERT OR UPDATE OF application_profile_id ON profile_cv_skills
    FOR EACH ROW EXECUTE FUNCTION require_profile_analysis_header();
CREATE TRIGGER require_profile_analysis_header
    BEFORE INSERT OR UPDATE OF application_profile_id ON profile_eligibility_conditions
    FOR EACH ROW EXECUTE FUNCTION require_profile_analysis_header();
CREATE TRIGGER guard_profile_analysis_header_removal
    BEFORE UPDATE OF analysis_analyzed_at ON application_profiles
    FOR EACH ROW WHEN (OLD.analysis_analyzed_at IS NOT NULL AND NEW.analysis_analyzed_at IS NULL)
    EXECUTE FUNCTION guard_profile_analysis_header_removal();

-- Versioned rubric and blueprint objectives.
CREATE TABLE profile_objectives (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    objective_code TEXT,
    requirement_code TEXT,
    skill_code TEXT,
    claim TEXT,
    requirement_kind TEXT,
    target_depth SMALLINT CHECK (target_depth IS NULL OR target_depth BETWEEN 1 AND 4),
    depth_basis TEXT,
    depth_rationale TEXT,
    extension_depth SMALLINT CHECK (extension_depth IS NULL OR extension_depth BETWEEN 1 AND 4),
    estimated_seconds INTEGER,
    rubric_fingerprint TEXT,
    criteria_present BOOLEAN NOT NULL DEFAULT FALSE,
    modes_present BOOLEAN NOT NULL DEFAULT FALSE,
    depth_spans_present BOOLEAN NOT NULL DEFAULT FALSE,
    jd_spans_present BOOLEAN NOT NULL DEFAULT FALSE,
    blueprint_revision INTEGER NOT NULL DEFAULT 0 CHECK (blueprint_revision >= 0),
    UNIQUE (application_profile_id, blueprint_revision, sort_order),
    UNIQUE (application_profile_id, blueprint_revision, objective_code)
);

CREATE INDEX idx_profile_objectives_profile_order ON profile_objectives(application_profile_id, sort_order, id);
CREATE INDEX idx_profile_objectives_skill ON profile_objectives(application_profile_id, skill_code);

CREATE FUNCTION require_blueprint_header()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM application_profiles
    WHERE id = NEW.application_profile_id AND blueprint_has_objectives IS TRUE FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Blueprint objectives require an active blueprint on the profile'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION guard_blueprint_header_removal()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM profile_objectives WHERE application_profile_id = NEW.id) THEN
        RAISE EXCEPTION 'Delete blueprint objectives before removing the blueprint header'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER require_blueprint_header
    BEFORE INSERT OR UPDATE OF application_profile_id ON profile_objectives
    FOR EACH ROW EXECUTE FUNCTION require_blueprint_header();
CREATE TRIGGER guard_blueprint_header_removal
    BEFORE UPDATE OF blueprint_has_objectives ON application_profiles
    FOR EACH ROW WHEN (OLD.blueprint_has_objectives IS TRUE AND NEW.blueprint_has_objectives IS NOT TRUE)
    EXECUTE FUNCTION guard_blueprint_header_removal();

-- Rubric and blueprint criteria.
CREATE TABLE profile_criteria (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_objective_id UUID NOT NULL REFERENCES profile_objectives(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    criterion_code TEXT,
    description TEXT,
    is_essential BOOLEAN,
    below_target TEXT,
    at_target TEXT,
    above_target TEXT,
    expected_evidence_override TEXT,
    CONSTRAINT uq_profile_criteria_objective_order UNIQUE (profile_objective_id, sort_order),
    CONSTRAINT uq_profile_criteria_objective_code UNIQUE (profile_objective_id, criterion_code),
    CONSTRAINT ck_profile_criteria_expected_override CHECK (
        expected_evidence_override IS NULL OR expected_evidence_override IS DISTINCT FROM at_target
    )
);

CREATE INDEX idx_profile_criteria_objective_order ON profile_criteria(profile_objective_id, sort_order, id);

CREATE TABLE profile_blueprint_modes (
    profile_objective_id UUID NOT NULL REFERENCES profile_objectives(id) ON DELETE CASCADE,
    mode_index INTEGER NOT NULL CHECK (mode_index >= 0),
    mode TEXT NOT NULL,
    criterion_indices_present BOOLEAN NOT NULL,
    PRIMARY KEY (profile_objective_id, mode_index)
);

CREATE TABLE profile_blueprint_mode_criteria (
    profile_objective_id UUID NOT NULL,
    mode_index INTEGER NOT NULL,
    criterion_index INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK (position > 0),
    PRIMARY KEY (profile_objective_id, mode_index, criterion_index),
    UNIQUE (profile_objective_id, mode_index, position),
    FOREIGN KEY (profile_objective_id, mode_index)
        REFERENCES profile_blueprint_modes(profile_objective_id, mode_index) ON DELETE CASCADE,
    FOREIGN KEY (profile_objective_id, criterion_index)
        REFERENCES profile_criteria(profile_objective_id, sort_order) ON DELETE CASCADE
);

-- Unified evidence spans, quotes, and outcomes for CV-JD analysis and blueprint objectives.
CREATE TABLE profile_evidence_texts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_skill_id UUID REFERENCES profile_skills(id) ON DELETE CASCADE,
    cv_skill_id UUID REFERENCES profile_cv_skills(id) ON DELETE CASCADE,
    eligibility_condition_id UUID REFERENCES profile_eligibility_conditions(id) ON DELETE CASCADE,
    skill_task_id UUID REFERENCES profile_skill_tasks(id) ON DELETE CASCADE,
    profile_objective_id UUID REFERENCES profile_objectives(id) ON DELETE CASCADE,
    kind VARCHAR(16) NOT NULL CHECK (kind IN (
        'SKILL_JD', 'CV_SKILL', 'ELIGIBILITY_CV',
        'TASK_EVIDENCE', 'TASK_OUTCOME', 'TASK_VERIFY',
        'OBJECTIVE_DEPTH', 'OBJECTIVE_JD'
    )),
    content TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT ck_profile_evidence_texts_owner CHECK (
        num_nonnulls(profile_skill_id, cv_skill_id, eligibility_condition_id, skill_task_id, profile_objective_id) = 1
    ),
    CONSTRAINT ck_profile_evidence_texts_kind_owner CHECK (
        (kind = 'SKILL_JD' AND profile_skill_id IS NOT NULL)
        OR (kind = 'CV_SKILL' AND cv_skill_id IS NOT NULL)
        OR (kind = 'ELIGIBILITY_CV' AND eligibility_condition_id IS NOT NULL)
        OR (kind IN ('TASK_EVIDENCE', 'TASK_OUTCOME', 'TASK_VERIFY') AND skill_task_id IS NOT NULL)
        OR (kind IN ('OBJECTIVE_DEPTH', 'OBJECTIVE_JD') AND profile_objective_id IS NOT NULL)
    )
);

CREATE INDEX idx_profile_evidence_texts_skill
    ON profile_evidence_texts(profile_skill_id, sort_order, id) WHERE profile_skill_id IS NOT NULL;
CREATE INDEX idx_profile_evidence_texts_cv_skill
    ON profile_evidence_texts(cv_skill_id, sort_order, id) WHERE cv_skill_id IS NOT NULL;
CREATE INDEX idx_profile_evidence_texts_eligibility
    ON profile_evidence_texts(eligibility_condition_id, sort_order, id) WHERE eligibility_condition_id IS NOT NULL;
CREATE INDEX idx_profile_evidence_texts_task
    ON profile_evidence_texts(skill_task_id, kind, sort_order, id) WHERE skill_task_id IS NOT NULL;
CREATE INDEX idx_profile_evidence_texts_objective
    ON profile_evidence_texts(profile_objective_id, kind, sort_order, id) WHERE profile_objective_id IS NOT NULL;

CREATE TABLE profile_source_checks (
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 0),
    topic TEXT NOT NULL,
    jd_quote TEXT NOT NULL,
    cv_quote TEXT,
    status TEXT NOT NULL CHECK (status IN ('CV_EVIDENCE','TRANSFERABLE','NEEDS_VERIFICATION')),
    PRIMARY KEY (application_profile_id, position)
);

CREATE FUNCTION insert_profile_blueprint_revision(target UUID, revision INTEGER, payload JSONB)
RETURNS VOID LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO profile_objectives (
        id, application_profile_id, blueprint_revision, sort_order, objective_code, requirement_code, skill_code, claim,
        requirement_kind, target_depth, depth_basis, depth_rationale, extension_depth, estimated_seconds,
        rubric_fingerprint, criteria_present, modes_present, depth_spans_present, jd_spans_present
    )
    SELECT gen_random_uuid(), target, revision, (pos - 1)::integer, obj->>'objective_id', obj->>'requirement_id',
        obj->>'skill_id', obj->>'claim', obj->>'requirement_kind', (obj->>'target_depth')::smallint,
        obj->>'depth_basis', obj->>'depth_rationale', (obj->>'extension_depth')::smallint,
        (obj->>'estimated_seconds')::integer, obj->>'rubric_fingerprint',
        jsonb_typeof(obj->'criteria') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'suitable_modes') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'depth_evidence_spans') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'jd_evidence_spans') IS NOT DISTINCT FROM 'array'
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos);

    INSERT INTO profile_criteria (
        id, profile_objective_id, sort_order, criterion_code, description, is_essential,
        below_target, at_target, above_target, expected_evidence_override
    )
    SELECT gen_random_uuid(), po.id, (c.pos - 1)::integer, crit->>'criterion_id', crit->>'description',
        (crit->>'essential')::boolean, crit->>'below_target', crit->>'at_target', crit->>'above_target',
        NULLIF(crit->>'expected_evidence', crit->>'at_target')
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'criteria', 'null'::jsonb)) WITH ORDINALITY AS c(crit, pos);

    INSERT INTO profile_blueprint_modes (profile_objective_id, mode_index, mode, criterion_indices_present)
    SELECT po.id, (m.pos - 1)::integer, mode_data->>'mode',
        jsonb_typeof(mode_data->'criterion_indices') IS NOT DISTINCT FROM 'array'
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos);

    INSERT INTO profile_blueprint_mode_criteria (profile_objective_id, mode_index, criterion_index, position)
    SELECT po.id, (m.pos - 1)::integer, criterion_index::integer, c.pos::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(mode_data->'criterion_indices', 'null'::jsonb)) WITH ORDINALITY AS c(criterion_index, pos);

    INSERT INTO profile_evidence_texts (id, profile_objective_id, kind, content, sort_order)
    SELECT gen_random_uuid(), po.id, span.kind, s.content, (s.pos - 1)::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL (VALUES ('OBJECTIVE_DEPTH', obj->'depth_evidence_spans'), ('OBJECTIVE_JD', obj->'jd_evidence_spans'))
        AS span(kind, values_json)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(span.values_json, 'null'::jsonb)) WITH ORDINALITY AS s(content, pos);
END;
$$;

CREATE FUNCTION store_profile_blueprint_if_absent(target UUID, payload JSONB)
RETURNS INTEGER LANGUAGE plpgsql AS $$
BEGIN
    UPDATE application_profiles
    SET blueprint_has_objectives = jsonb_typeof(payload->'objectives') IS NOT DISTINCT FROM 'array',
        blueprint_revision = 1
    WHERE id = target AND blueprint_has_objectives IS NULL;
    IF NOT FOUND THEN RETURN 0; END IF;
    PERFORM insert_profile_blueprint_revision(target, 1, payload);
    RETURN 1;
END;
$$;

CREATE FUNCTION read_profile_blueprint_revision(target UUID, revision INTEGER)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN b.blueprint_has_objectives THEN jsonb_build_object('objectives', COALESCE((
        SELECT jsonb_agg(jsonb_strip_nulls(jsonb_build_object(
            'objective_id', o.objective_code,
            'requirement_id', o.requirement_code,
            'skill_id', o.skill_code,
            'claim', o.claim,
            'requirement_kind', o.requirement_kind,
            'target_depth', o.target_depth,
            'depth_basis', o.depth_basis,
            'depth_rationale', o.depth_rationale,
            'extension_depth', o.extension_depth,
            'estimated_seconds', o.estimated_seconds,
            'rubric_fingerprint', o.rubric_fingerprint,
            'criteria', CASE WHEN o.criteria_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'criterion_id', c.criterion_code,
                    'description', c.description,
                    'essential', c.is_essential,
                    'below_target', c.below_target,
                    'at_target', c.at_target,
                    'above_target', c.above_target,
                    'expected_evidence', COALESCE(c.expected_evidence_override, c.at_target)
                ) ORDER BY c.sort_order)
                FROM profile_criteria c
                WHERE c.profile_objective_id = o.id
            ), '[]'::jsonb) END,
            'suitable_modes', CASE WHEN o.modes_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'mode', m.mode,
                    'criterion_indices', CASE WHEN m.criterion_indices_present THEN COALESCE((
                        SELECT jsonb_agg(mc.criterion_index ORDER BY mc.position)
                        FROM profile_blueprint_mode_criteria mc
                        WHERE mc.profile_objective_id = m.profile_objective_id
                          AND mc.mode_index = m.mode_index
                    ), '[]'::jsonb) END
                ) ORDER BY m.mode_index)
                FROM profile_blueprint_modes m
                WHERE m.profile_objective_id = o.id
            ), '[]'::jsonb) END,
            'depth_evidence_spans', CASE WHEN o.depth_spans_present THEN COALESCE((
                SELECT jsonb_agg(s.content ORDER BY s.sort_order, s.id)
                FROM profile_evidence_texts s
                WHERE s.profile_objective_id = o.id AND s.kind = 'OBJECTIVE_DEPTH'
            ), '[]'::jsonb) END,
            'jd_evidence_spans', CASE WHEN o.jd_spans_present THEN COALESCE((
                SELECT jsonb_agg(s.content ORDER BY s.sort_order, s.id)
                FROM profile_evidence_texts s
                WHERE s.profile_objective_id = o.id AND s.kind = 'OBJECTIVE_JD'
            ), '[]'::jsonb) END
        )) ORDER BY o.sort_order)
        FROM profile_objectives o WHERE o.application_profile_id = b.id AND o.blueprint_revision = revision
    ), '[]'::jsonb)) ELSE '{}'::jsonb END
    FROM application_profiles b WHERE b.id = target AND b.blueprint_has_objectives IS NOT NULL;
$$;

CREATE FUNCTION read_profile_blueprint(target UUID)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT read_profile_blueprint_revision(id, blueprint_revision)
    FROM application_profiles WHERE id = target;
$$;

-- Compare grading definitions independently of session queue order and omitted redundant evidence text.
CREATE FUNCTION blueprint_scoring_definition(obj JSONB) RETURNS JSONB LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_array(obj->'objective_id', obj->'skill_id', obj->'requirement_id', obj->'target_depth',
        (SELECT jsonb_agg(c || jsonb_build_object('expected_evidence', coalesce(c->>'expected_evidence', c->>'at_target')) ORDER BY pos)
         FROM jsonb_array_elements(obj->'criteria') WITH ORDINALITY t(c,pos)));
$$;

CREATE FUNCTION bind_interview_blueprint(profile UUID, snapshot JSONB) RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE
    current_revision INTEGER;
    stored JSONB;
    candidate JSONB;
    different BOOLEAN;
    partial_run BOOLEAN := jsonb_typeof(snapshot->'recheck_target') = 'object';
BEGIN
    SELECT blueprint_revision INTO STRICT current_revision FROM application_profiles WHERE id=profile FOR UPDATE;
    stored := read_profile_blueprint(profile);
    WITH objectives AS (
        SELECT s.value->'objective' obj, b.position
        FROM jsonb_each(snapshot->'objectives') s
        LEFT JOIN jsonb_array_elements(stored->'objectives') WITH ORDINALITY b(def,position)
            ON b.def->>'objective_id'=s.key
        WHERE s.value#>>'{objective,skill_id}' <> 'behavioral_competency'
    )
    SELECT jsonb_build_object('objectives',jsonb_agg(obj ORDER BY position, obj->>'objective_id'))
        INTO candidate FROM objectives;
    IF jsonb_typeof(candidate->'objectives') IS DISTINCT FROM 'array' THEN RETURN -1; END IF;
    IF stored IS NULL THEN
        IF partial_run IS TRUE THEN RETURN -1; END IF;
        PERFORM store_profile_blueprint_if_absent(profile,candidate);
        RETURN 1;
    END IF;
    -- Only a complete blueprint for the same profile requirements may become the active version.
    IF EXISTS (
        SELECT 1 FROM jsonb_array_elements(candidate->'objectives') a
        FULL JOIN jsonb_array_elements(stored->'objectives') b ON a->>'objective_id'=b->>'objective_id'
        WHERE (a IS NULL AND partial_run IS NOT TRUE) OR b IS NULL OR
              (a IS NOT NULL AND (a->'requirement_id' IS DISTINCT FROM b->'requirement_id'
                                OR a->'skill_id' IS DISTINCT FROM b->'skill_id'))
    ) THEN RETURN -1; END IF;
    SELECT EXISTS (
        SELECT 1 FROM jsonb_array_elements(candidate->'objectives') a
        JOIN jsonb_array_elements(stored->'objectives') b ON a->>'objective_id'=b->>'objective_id'
        WHERE blueprint_scoring_definition(a) IS DISTINCT FROM blueprint_scoring_definition(b)
    ) INTO different;
    IF current_revision > 0 OR partial_run IS TRUE OR snapshot#>>'{config,session_purpose}'='PRACTICE' THEN
        RETURN CASE WHEN different THEN -1 ELSE current_revision END;
    END IF;
    UPDATE application_profiles SET blueprint_revision=1 WHERE id=profile;
    PERFORM insert_profile_blueprint_revision(profile,1,candidate);
    RETURN 1;
END;
$$;

-- Interview sessions, presets, and evidence

CREATE TABLE interview_sessions (
    id UUID PRIMARY KEY,
    standalone_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    application_profile_id UUID,
    attempt_number INTEGER CHECK (attempt_number IS NULL OR attempt_number > 0),
    resume_id UUID,
    jd_id UUID,
    role_title VARCHAR(255),
    status VARCHAR(32) NOT NULL DEFAULT 'NOT_STARTED'
        CHECK (status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED')),
    interaction_mode VARCHAR(16) CHECK (interaction_mode IS NULL OR interaction_mode IN ('TEXT', 'VOICE')),
    session_purpose VARCHAR(16) NOT NULL DEFAULT 'ASSESSMENT'
        CHECK (session_purpose IN ('ASSESSMENT', 'PRACTICE', 'RECHECK')),
    focused_question_mode VARCHAR(32) CHECK (
        focused_question_mode IS NULL OR focused_question_mode IN (
            'CODING', 'DEBUGGING', 'DESIGN', 'TECHNICAL_EXPLANATION', 'BEHAVIORAL'
        )
    ),
    termination_reason VARCHAR(64),
    weighted_readiness_percent SMALLINT
        CHECK (weighted_readiness_percent IS NULL OR weighted_readiness_percent BETWEEN 0 AND 100),
    user_rating SMALLINT CHECK (user_rating IS NULL OR user_rating BETWEEN 1 AND 5),
    user_feedback_text TEXT,
    state_version BIGINT NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    grading_due_at TIMESTAMPTZ,
    grading_attempt INTEGER NOT NULL DEFAULT 0 CHECK (grading_attempt >= 0),
    public_payload_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    blueprint_revision INTEGER CHECK (blueprint_revision >= 0),
    CONSTRAINT uq_interview_sessions_user_and_id UNIQUE (standalone_user_id, id),
    CONSTRAINT uq_interview_sessions_profile_and_id UNIQUE (application_profile_id, id),
    CONSTRAINT uq_interview_sessions_profile_attempt UNIQUE (application_profile_id, attempt_number),
    CONSTRAINT ck_interview_sessions_standalone_owner CHECK ((application_profile_id IS NULL) = (standalone_user_id IS NOT NULL)),
    CONSTRAINT ck_session_profile_exclusivity CHECK (
        (application_profile_id IS NULL AND attempt_number IS NULL)
        OR (application_profile_id IS NOT NULL AND attempt_number IS NOT NULL AND resume_id IS NULL AND jd_id IS NULL)
    ),
    CONSTRAINT fk_interview_sessions_profile
        FOREIGN KEY (application_profile_id)
        REFERENCES application_profiles(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT fk_interview_sessions_resume
        FOREIGN KEY (standalone_user_id, resume_id)
        REFERENCES resumes(user_id, id) ON DELETE SET NULL (resume_id) DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT fk_interview_sessions_jd
        FOREIGN KEY (standalone_user_id, jd_id)
        REFERENCES job_descriptions(user_id, id) ON DELETE SET NULL (jd_id) DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX idx_interview_sessions_user_created ON interview_sessions(standalone_user_id, created_at DESC);
CREATE INDEX idx_interview_sessions_profile
    ON interview_sessions(application_profile_id, attempt_number DESC) WHERE application_profile_id IS NOT NULL;
CREATE UNIQUE INDEX uq_profile_active_session
    ON interview_sessions(application_profile_id)
    WHERE application_profile_id IS NOT NULL AND status IN ('NOT_STARTED', 'IN_PROGRESS');
CREATE INDEX idx_interview_sessions_grading_due ON interview_sessions(grading_due_at) WHERE grading_due_at IS NOT NULL;
CREATE INDEX idx_interview_sessions_started ON interview_sessions(started_at) WHERE started_at IS NOT NULL;
CREATE INDEX idx_interview_sessions_ended ON interview_sessions(ended_at) WHERE ended_at IS NOT NULL;
CREATE INDEX idx_interview_sessions_resume ON interview_sessions(resume_id) WHERE resume_id IS NOT NULL;
CREATE INDEX idx_interview_sessions_jd ON interview_sessions(jd_id) WHERE jd_id IS NOT NULL;

CREATE FUNCTION guard_interview_owner_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF coalesce(NEW.standalone_user_id, application_profile_owner(NEW.application_profile_id))
        IS DISTINCT FROM coalesce(OLD.standalone_user_id, application_profile_owner(OLD.application_profile_id)) THEN
        RAISE EXCEPTION 'The owner of an interview session cannot be changed'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_interview_owner_change
    BEFORE UPDATE OF standalone_user_id, application_profile_id ON interview_sessions
    FOR EACH ROW
    WHEN (OLD.standalone_user_id IS DISTINCT FROM NEW.standalone_user_id
       OR OLD.application_profile_id IS DISTINCT FROM NEW.application_profile_id)
    EXECUTE FUNCTION guard_interview_owner_change();

-- Unified configuration table for both interview sessions and system interview presets.
CREATE TABLE interview_configurations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id UUID UNIQUE REFERENCES interview_sessions(id) ON DELETE CASCADE,
    system_preset_key VARCHAR(40) UNIQUE CHECK (
        system_preset_key IS NULL OR system_preset_key ~ '^[a-z0-9][a-z0-9-]{1,39}$'
    ),
    preset_revision INTEGER CHECK (preset_revision > 0),
    interaction_mode TEXT CHECK (interaction_mode IN ('TEXT', 'VOICE')),
    session_purpose TEXT CHECK (session_purpose IN ('ASSESSMENT', 'PRACTICE', 'RECHECK')),
    focused_question_mode TEXT,
    max_questions INTEGER CHECK (max_questions BETWEEN 1 AND 40),
    duration_seconds INTEGER CHECK (duration_seconds BETWEEN 60 AND 7200),
    max_questions_per_objective INTEGER CHECK (max_questions_per_objective BETWEEN 1 AND 40),
    include_mastered_skills BOOLEAN,
    include_behavioral_in_mixed BOOLEAN,
    recheck_task_id BIGINT CHECK (recheck_task_id > 0),
    recheck_checklist_item_id BIGINT CHECK (recheck_checklist_item_id > 0),
    preset_label VARCHAR(120),
    is_custom_preset BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT ck_interview_configurations_custom_preset CHECK (
        NOT is_custom_preset
        OR (system_preset_key IS NOT NULL AND preset_label IS NOT NULL AND btrim(preset_label) <> '')
    ),
    CONSTRAINT ck_interview_configurations_owner CHECK (num_nonnulls(session_id, system_preset_key) = 1),
    CONSTRAINT ck_interview_configurations_preset_revision CHECK ((system_preset_key IS NULL) = (preset_revision IS NULL)),
    CONSTRAINT ck_interview_configurations_recheck_pair CHECK ((recheck_task_id IS NULL) = (recheck_checklist_item_id IS NULL))
);

CREATE TABLE interview_configuration_focus_skills (
    configuration_id BIGINT NOT NULL REFERENCES interview_configurations(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    skill_code TEXT NOT NULL,
    PRIMARY KEY (configuration_id, position)
);

CREATE VIEW interview_configuration_payloads AS
SELECT c.session_id,
       c.system_preset_key,
       c.preset_revision,
       jsonb_strip_nulls(jsonb_build_object(
           'interaction_mode', c.interaction_mode,
           'session_purpose', c.session_purpose,
           'focused_question_mode', c.focused_question_mode,
           'max_questions', c.max_questions,
           'duration_seconds', c.duration_seconds,
           'max_questions_per_objective', c.max_questions_per_objective,
           'include_mastered_skills', c.include_mastered_skills,
           'include_behavioral_in_mixed', c.include_behavioral_in_mixed,
           'recheck', CASE WHEN c.recheck_checklist_item_id IS NOT NULL THEN
               jsonb_build_object('taskId', c.recheck_task_id, 'checklistItemId', c.recheck_checklist_item_id) END,
           'focus_skill_ids', (
               SELECT jsonb_agg(f.skill_code ORDER BY f.position)
               FROM interview_configuration_focus_skills f
               WHERE f.configuration_id = c.id
           )
       )) AS payload
FROM interview_configurations c;

CREATE FUNCTION store_interview_configuration(payload JSONB, owner_session UUID)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE
    configuration_id BIGINT;
BEGIN
    DELETE FROM interview_configurations WHERE session_id = owner_session;
    IF payload IS NULL THEN
        RETURN;
    END IF;

    INSERT INTO interview_configurations (
        session_id, interaction_mode, session_purpose, focused_question_mode,
        max_questions, duration_seconds, max_questions_per_objective,
        include_mastered_skills, include_behavioral_in_mixed,
        recheck_task_id, recheck_checklist_item_id
    )
    VALUES (
        owner_session,
        payload->>'interaction_mode',
        payload->>'session_purpose',
        payload->>'focused_question_mode',
        (payload->>'max_questions')::integer,
        (payload->>'duration_seconds')::integer,
        (payload->>'max_questions_per_objective')::integer,
        (payload->>'include_mastered_skills')::boolean,
        (payload->>'include_behavioral_in_mixed')::boolean,
        (payload #>> '{recheck,taskId}')::bigint,
        (payload #>> '{recheck,checklistItemId}')::bigint
    )
    RETURNING id INTO configuration_id;

    INSERT INTO interview_configuration_focus_skills (configuration_id, position, skill_code)
    SELECT configuration_id, pos, skill_code
    FROM jsonb_array_elements_text(NULLIF(payload->'focus_skill_ids', 'null'::jsonb))
        WITH ORDINALITY AS skills(skill_code, pos);
END;
$$;

CREATE FUNCTION save_system_interview_preset(target_preset VARCHAR, expected_revision INTEGER, payload JSONB)
RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE
    target_config_id BIGINT;
    next_revision INTEGER;
BEGIN
    IF expected_revision = 0 THEN
        INSERT INTO interview_configurations (
            system_preset_key, preset_revision, interaction_mode, session_purpose, focused_question_mode,
            max_questions, duration_seconds, max_questions_per_objective,
            include_mastered_skills, include_behavioral_in_mixed,
            recheck_task_id, recheck_checklist_item_id
        )
        VALUES (
            target_preset, 1,
            payload->>'interaction_mode',
            payload->>'session_purpose',
            payload->>'focused_question_mode',
            (payload->>'max_questions')::integer,
            (payload->>'duration_seconds')::integer,
            (payload->>'max_questions_per_objective')::integer,
            (payload->>'include_mastered_skills')::boolean,
            (payload->>'include_behavioral_in_mixed')::boolean,
            (payload #>> '{recheck,taskId}')::bigint,
            (payload #>> '{recheck,checklistItemId}')::bigint
        )
        ON CONFLICT (system_preset_key) DO NOTHING
        RETURNING id, preset_revision INTO target_config_id, next_revision;
    ELSE
        UPDATE interview_configurations
        SET preset_revision = preset_revision + 1,
            interaction_mode = payload->>'interaction_mode',
            session_purpose = payload->>'session_purpose',
            focused_question_mode = payload->>'focused_question_mode',
            max_questions = (payload->>'max_questions')::integer,
            duration_seconds = (payload->>'duration_seconds')::integer,
            max_questions_per_objective = (payload->>'max_questions_per_objective')::integer,
            include_mastered_skills = (payload->>'include_mastered_skills')::boolean,
            include_behavioral_in_mixed = (payload->>'include_behavioral_in_mixed')::boolean,
            recheck_task_id = (payload #>> '{recheck,taskId}')::bigint,
            recheck_checklist_item_id = (payload #>> '{recheck,checklistItemId}')::bigint
        WHERE system_preset_key = target_preset AND preset_revision = expected_revision
        RETURNING id, preset_revision INTO target_config_id, next_revision;
    END IF;

    IF target_config_id IS NULL THEN
        RETURN NULL;
    END IF;

    DELETE FROM interview_configuration_focus_skills WHERE configuration_id = target_config_id;
    INSERT INTO interview_configuration_focus_skills (configuration_id, position, skill_code)
    SELECT target_config_id, pos, skill_code
    FROM jsonb_array_elements_text(NULLIF(payload->'focus_skill_ids', 'null'::jsonb))
        WITH ORDINALITY AS skills(skill_code, pos);

    RETURN next_revision;
END;
$$;

CREATE FUNCTION read_interview_session_configuration(target UUID)
RETURNS TEXT LANGUAGE sql STABLE AS $$
    SELECT payload::text FROM interview_configuration_payloads WHERE session_id = target;
$$;

CREATE TABLE interview_turns (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    external_turn_id VARCHAR(128) NOT NULL,
    turn_index INTEGER NOT NULL CHECK (turn_index >= 1),
    profile_objective_id UUID REFERENCES profile_objectives(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    objective_code VARCHAR(128),
    question_mode VARCHAR(32) CHECK (
        question_mode IS NULL OR question_mode IN (
            'CODING', 'DEBUGGING', 'DESIGN', 'TECHNICAL_EXPLANATION', 'BEHAVIORAL'
        )
    ),
    question_depth SMALLINT CHECK (question_depth IS NULL OR question_depth BETWEEN 1 AND 4),
    action VARCHAR(32),
    question_text TEXT NOT NULL,
    answer_text TEXT,
    submitted_code TEXT,
    feedback_text TEXT,
    is_pending BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_interview_turns_session_external UNIQUE (session_id, external_turn_id)
);

CREATE INDEX idx_interview_turns_session_order ON interview_turns(session_id, turn_index, created_at);
CREATE INDEX idx_interview_turns_objective ON interview_turns(profile_objective_id)
    WHERE profile_objective_id IS NOT NULL;

CREATE TABLE interview_objective_assessments (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    profile_objective_id UUID REFERENCES profile_objectives(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    skill_code VARCHAR(128) NOT NULL,
    objective_code VARCHAR(128) NOT NULL,
    assessment VARCHAR(32) NOT NULL CHECK (assessment IN (
        'NOT_ASSESSED', 'INSUFFICIENT_EVIDENCE', 'NOT_DEMONSTRATED',
        'DEMONSTRATED_BELOW_TARGET', 'DEMONSTRATED_AT_TARGET', 'DEMONSTRATED_ABOVE_TARGET'
    )),
    lifecycle VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_interview_obj_assess_session_code UNIQUE (session_id, objective_code)
);

CREATE INDEX idx_interview_obj_assess_session ON interview_objective_assessments(session_id);
CREATE INDEX idx_interview_obj_assess_assessment ON interview_objective_assessments(assessment, skill_code);
CREATE INDEX idx_interview_obj_assess_objective ON interview_objective_assessments(profile_objective_id)
    WHERE profile_objective_id IS NOT NULL;

CREATE TABLE interview_evidences (
    id UUID PRIMARY KEY,
    turn_id UUID NOT NULL REFERENCES interview_turns(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    profile_criterion_id UUID REFERENCES profile_criteria(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    criterion_code VARCHAR(128) NOT NULL,
    observation VARCHAR(32) NOT NULL CHECK (observation IN ('SUPPORTS', 'CONTRADICTS', 'UNCLEAR', 'NO_EVIDENCE')),
    performance VARCHAR(32) NOT NULL CHECK (performance IN ('ABOVE', 'AT_TARGET', 'BELOW', 'UNDETERMINED')),
    response_excerpt TEXT NOT NULL,
    rationale TEXT,
    question_depth SMALLINT CHECK (question_depth IS NULL OR question_depth BETWEEN 1 AND 4),
    is_independent BOOLEAN NOT NULL DEFAULT TRUE,
    is_extension BOOLEAN NOT NULL DEFAULT FALSE,
    explicit_inability BOOLEAN NOT NULL DEFAULT FALSE,
    evidence_scope VARCHAR(255)
);

CREATE INDEX idx_interview_evidences_turn ON interview_evidences(turn_id);
CREATE INDEX idx_interview_evidences_criterion ON interview_evidences(profile_criterion_id)
    WHERE profile_criterion_id IS NOT NULL;

CREATE TABLE interview_commands (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    request_id UUID NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response_payload_id BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_interview_commands_session_request UNIQUE (session_id, request_id)
);

CREATE INDEX idx_command_response_payload ON interview_commands(session_id, response_payload_id);

-- Study plans, tasks, and criterion rechecks

CREATE TABLE study_plans (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    source_session_id UUID,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    target_completion_percent NUMERIC(5,2) NOT NULL DEFAULT 80.00
        CHECK (target_completion_percent BETWEEN 0 AND 100),
    target_date DATE,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ARCHIVED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT fk_study_plan_source
        FOREIGN KEY (application_profile_id, source_session_id)
        REFERENCES interview_sessions(application_profile_id, id) ON DELETE SET NULL (source_session_id)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE UNIQUE INDEX uq_study_plans_active_profile
    ON study_plans(application_profile_id) WHERE status = 'ACTIVE';
CREATE INDEX idx_study_plans_profile_source ON study_plans(application_profile_id, source_session_id);

CREATE TABLE study_tasks (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    plan_id BIGINT NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    parent_task_id BIGINT,
    skill_code VARCHAR(128),
    source_profile_skill_id UUID REFERENCES profile_skills(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    source_profile_objective_id UUID REFERENCES profile_objectives(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    source_session_id UUID REFERENCES interview_sessions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    title VARCHAR(255) NOT NULL,
    notes TEXT,
    status VARCHAR(16) NOT NULL DEFAULT 'TODO' CHECK (status IN ('TODO', 'IN_PROGRESS', 'DONE')),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_study_tasks_plan_id_id UNIQUE (plan_id, id),
    CONSTRAINT ck_study_tasks_parent_not_self CHECK (parent_task_id <> id),
    CONSTRAINT ck_study_tasks_done_timestamp CHECK ((status = 'DONE') = (completed_at IS NOT NULL)),
    CONSTRAINT fk_study_tasks_parent
        FOREIGN KEY (plan_id, parent_task_id)
        REFERENCES study_tasks(plan_id, id) ON DELETE SET NULL (parent_task_id) DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX idx_study_tasks_plan_order ON study_tasks(plan_id, sort_order, id);
CREATE INDEX idx_study_tasks_parent ON study_tasks(plan_id, parent_task_id) WHERE parent_task_id IS NOT NULL;
CREATE INDEX idx_study_tasks_source_skill ON study_tasks(plan_id, source_profile_skill_id)
    WHERE source_profile_skill_id IS NOT NULL;
CREATE INDEX idx_study_tasks_source_objective ON study_tasks(plan_id, source_profile_objective_id)
    WHERE source_profile_objective_id IS NOT NULL;

CREATE TABLE study_task_checklist_items (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    task_id BIGINT NOT NULL REFERENCES study_tasks(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    source_profile_criterion_id UUID REFERENCES profile_criteria(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    source_session_id UUID REFERENCES interview_sessions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    content VARCHAR(500) NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    recheck_state VARCHAR(16),
    CONSTRAINT ck_study_checklist_recheck_state CHECK (
        recheck_state IN ('STUDYING', 'READY', 'FOLLOW_UP', 'VERIFIED')
    )
);

CREATE UNIQUE INDEX uq_study_checklist_recheck_task
    ON study_task_checklist_items(task_id) WHERE recheck_state IS NOT NULL;
CREATE INDEX idx_study_task_checklist_task_order ON study_task_checklist_items(task_id, sort_order, id);
CREATE INDEX idx_study_task_checklist_criterion ON study_task_checklist_items(source_profile_criterion_id)
    WHERE source_profile_criterion_id IS NOT NULL;

CREATE TABLE study_task_resources (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    task_id BIGINT NOT NULL REFERENCES study_tasks(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    url VARCHAR(2048),
    file_name VARCHAR(255),
    file_data BYTEA,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT ck_study_task_resource_payload CHECK (
        (url IS NOT NULL AND file_name IS NULL AND file_data IS NULL)
        OR (url IS NULL AND file_name IS NOT NULL AND file_data IS NOT NULL
            AND octet_length(file_data) BETWEEN 1 AND 10485760)
    )
);

CREATE INDEX idx_study_task_resources_task ON study_task_resources(task_id, id);
CREATE INDEX idx_study_resource_managed_cv ON study_task_resources(managed_cv_id(url));
CREATE TRIGGER guard_study_resource_managed_cv
    BEFORE INSERT OR UPDATE OF url ON study_task_resources
    FOR EACH ROW EXECUTE FUNCTION guard_managed_cv_reference('url');

-- Analysis jobs, notifications, audit, and relational payloads

CREATE FUNCTION skill_gap_step_phase(current_step TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE
        WHEN current_step IN ('VALIDATE_INPUT', 'EXTRACT_SKILLS', 'EXTRACTION_READY', 'RETRIEVE_SKILLS',
            'WEIGHT_REQUIREMENTS', 'BUILD_GRAPH', 'SCORE_MATCH', 'ASSEMBLE_MATCH') THEN 'MATCHING'
        WHEN current_step IN ('PREPARE_EVIDENCE', 'ESTIMATE_PROFICIENCY', 'DETECT_GAPS') THEN 'SKILL_GAPS'
    END;
$$;

CREATE TABLE skill_gap_jobs (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    input_key VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    step VARCHAR(64),
    phase_override VARCHAR(32) CHECK (phase_override IN ('MATCHING', 'SKILL_GAPS', 'UNSPECIFIED')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim_token UUID,
    priority_at TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    claimed_at TIMESTAMPTZ,
    lease_until TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    failure_code VARCHAR(32),
    skill_count INTEGER CHECK (skill_count IS NULL OR skill_count >= 0),
    matching_score NUMERIC(5,4) CHECK (matching_score IS NULL OR matching_score BETWEEN 0 AND 1),
    degraded BOOLEAN,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    force_refresh BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT ck_skill_gap_jobs_phase_override CHECK (
        phase_override IS NULL OR phase_override IS DISTINCT FROM skill_gap_step_phase(step)
    )
);

CREATE UNIQUE INDEX skill_gap_active_input
    ON skill_gap_jobs(application_profile_id, input_key) WHERE status IN ('PENDING', 'RUNNING');
CREATE INDEX skill_gap_jobs_ready ON skill_gap_jobs(available_at) WHERE status = 'PENDING';
CREATE INDEX skill_gap_jobs_expired ON skill_gap_jobs(lease_until) WHERE status = 'RUNNING';
CREATE INDEX idx_skill_gap_job_history
    ON skill_gap_jobs(application_profile_id, input_key, created_at DESC, id DESC);
CREATE INDEX idx_skill_gap_jobs_profile_latest
    ON skill_gap_jobs(application_profile_id, created_at DESC, id DESC);
CREATE INDEX idx_skill_gap_job_priority
    ON skill_gap_jobs(priority_at) WHERE status = 'PENDING' AND priority_at IS NOT NULL;
CREATE INDEX idx_skill_gap_jobs_created_at ON skill_gap_jobs(created_at);

CREATE TABLE analysis_push_subscriptions (
    id UUID PRIMARY KEY,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    endpoint VARCHAR(2048) NOT NULL UNIQUE,
    p256dh TEXT NOT NULL,
    auth_key TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX analysis_push_owner ON analysis_push_subscriptions(owner_id);

CREATE TABLE analysis_push_deliveries (
    job_id UUID NOT NULL REFERENCES skill_gap_jobs(id) ON DELETE CASCADE,
    subscription_id UUID NOT NULL REFERENCES analysis_push_subscriptions(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at TIMESTAMPTZ DEFAULT clock_timestamp(),
    PRIMARY KEY (job_id, subscription_id)
);

CREATE INDEX analysis_push_due ON analysis_push_deliveries(available_at) WHERE available_at IS NOT NULL;

CREATE TABLE ai_runtime_configuration (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    revision BIGINT NOT NULL DEFAULT 0,
    credentials TEXT,
    updated_at TIMESTAMPTZ,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    has_overrides BOOLEAN NOT NULL DEFAULT FALSE,
    interview_model TEXT,
    fast_model TEXT,
    matching_model TEXT,
    verifier_model TEXT,
    skill_gap_model TEXT,
    embedding_model TEXT,
    embedding_revision TEXT,
    stt_model TEXT,
    tts_model TEXT,
    tts_voice TEXT,
    tts_format TEXT,
    tts_sample_rate INTEGER,
    simli_face_id TEXT,
    core_importance NUMERIC CHECK (core_importance BETWEEN 0 AND 1),
    fallback_depth INTEGER CHECK (fallback_depth BETWEEN 1 AND 4),
    reserve_followup_fraction NUMERIC CHECK (reserve_followup_fraction BETWEEN 0 AND 0.8),
    min_failure_contexts INTEGER CHECK (min_failure_contexts BETWEEN 2 AND 5),
    allow_extension_probes BOOLEAN,
    max_questions INTEGER CHECK (max_questions BETWEEN 1 AND 40),
    duration_seconds INTEGER CHECK (duration_seconds BETWEEN 60 AND 7200),
    max_questions_per_objective INTEGER,
    voice_enabled BOOLEAN,
    simli_avatar_enabled BOOLEAN,
    daily_quota INTEGER CHECK (daily_quota BETWEEN 0 AND 1000),
    CONSTRAINT ck_ai_runtime_max_per_obj CHECK (max_questions_per_objective BETWEEN 1 AND max_questions),
    CONSTRAINT ck_ai_runtime_has_overrides CHECK (
        has_overrides OR num_nonnulls(
            interview_model, fast_model, matching_model, verifier_model,
            skill_gap_model, embedding_model, embedding_revision, stt_model,
            tts_model, tts_voice, tts_format, tts_sample_rate,
            simli_face_id, core_importance, fallback_depth, reserve_followup_fraction,
            min_failure_contexts, allow_extension_probes, max_questions, duration_seconds,
            max_questions_per_objective, voice_enabled, simli_avatar_enabled, daily_quota
        ) = 0
    )
);

CREATE FUNCTION read_ai_runtime_overrides(target SMALLINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'models', jsonb_build_object(
            'interviewModel', interview_model,
            'fastModel', fast_model,
            'matchingModel', matching_model,
            'verifierModel', verifier_model,
            'skillGapModel', skill_gap_model,
            'embeddingModel', embedding_model,
            'embeddingRevision', embedding_revision,
            'sttModel', stt_model,
            'ttsModel', tts_model,
            'ttsVoice', tts_voice,
            'ttsFormat', tts_format,
            'ttsSampleRate', tts_sample_rate,
            'simliFaceId', simli_face_id
        ),
        'policy', jsonb_build_object(
            'coreImportance', core_importance,
            'fallbackDepth', fallback_depth,
            'reserveFollowupFraction', reserve_followup_fraction,
            'minFailureContexts', min_failure_contexts,
            'allowExtensionProbes', allow_extension_probes,
            'maxQuestions', max_questions,
            'durationSeconds', duration_seconds,
            'maxQuestionsPerObjective', max_questions_per_objective,
            'voiceEnabled', voice_enabled,
            'simliAvatarEnabled', simli_avatar_enabled,
            'dailyQuota', daily_quota
        )
    )
    FROM ai_runtime_configuration WHERE id = target AND has_overrides;
$$;

CREATE FUNCTION store_ai_runtime_overrides(target SMALLINT, payload JSONB)
RETURNS VOID LANGUAGE sql AS $$
    UPDATE ai_runtime_configuration
    SET has_overrides = payload IS NOT NULL,
        interview_model = (payload #>> '{models,interviewModel}'),
        fast_model = (payload #>> '{models,fastModel}'),
        matching_model = (payload #>> '{models,matchingModel}'),
        verifier_model = (payload #>> '{models,verifierModel}'),
        skill_gap_model = (payload #>> '{models,skillGapModel}'),
        embedding_model = (payload #>> '{models,embeddingModel}'),
        embedding_revision = (payload #>> '{models,embeddingRevision}'),
        stt_model = (payload #>> '{models,sttModel}'),
        tts_model = (payload #>> '{models,ttsModel}'),
        tts_voice = (payload #>> '{models,ttsVoice}'),
        tts_format = (payload #>> '{models,ttsFormat}'),
        tts_sample_rate = (payload #>> '{models,ttsSampleRate}')::integer,
        simli_face_id = (payload #>> '{models,simliFaceId}'),
        core_importance = (payload #>> '{policy,coreImportance}')::numeric,
        fallback_depth = (payload #>> '{policy,fallbackDepth}')::integer,
        reserve_followup_fraction = (payload #>> '{policy,reserveFollowupFraction}')::numeric,
        min_failure_contexts = (payload #>> '{policy,minFailureContexts}')::integer,
        allow_extension_probes = (payload #>> '{policy,allowExtensionProbes}')::boolean,
        max_questions = (payload #>> '{policy,maxQuestions}')::integer,
        duration_seconds = (payload #>> '{policy,durationSeconds}')::integer,
        max_questions_per_objective = (payload #>> '{policy,maxQuestionsPerObjective}')::integer,
        voice_enabled = (payload #>> '{policy,voiceEnabled}')::boolean,
        simli_avatar_enabled = (payload #>> '{policy,simliAvatarEnabled}')::boolean,
        daily_quota = (payload #>> '{policy,dailyQuota}')::integer
    WHERE id = target;
$$;

CREATE TABLE admin_audit_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT NOT NULL,
    peer_address VARCHAR(64),
    action VARCHAR(48) NOT NULL,
    legacy_target_type VARCHAR(32),
    target_code VARCHAR(140) NOT NULL,
    summary TEXT NOT NULL
);

CREATE INDEX idx_admin_audit_recent ON admin_audit_log(occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_actor ON admin_audit_log(actor_id, occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_action ON admin_audit_log(action, occurred_at DESC, id DESC);

CREATE TABLE admin_audit_changes (
    audit_id BIGINT NOT NULL REFERENCES admin_audit_log(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    field_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    PRIMARY KEY (audit_id, position)
);

-- Relational payload tree (0 JSON/JSONB columns in storage tables).
CREATE TABLE relational_payloads (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_session_id UUID UNIQUE REFERENCES interview_sessions(id) ON DELETE CASCADE,
    public_session_id UUID REFERENCES interview_sessions(id) ON DELETE CASCADE,
    audit_id BIGINT UNIQUE REFERENCES admin_audit_log(id) ON DELETE CASCADE,
    analysis_job_id UUID REFERENCES skill_gap_jobs(id) ON DELETE CASCADE,
    analysis_kind TEXT CHECK (analysis_kind IN ('EXTRACTION', 'RESULT')),
    public_fingerprint BYTEA,
    CONSTRAINT ck_relational_payloads_owner CHECK (
        num_nonnulls(snapshot_session_id, public_session_id, audit_id, analysis_job_id) = 1
    ),
    CONSTRAINT ck_relational_payloads_analysis_kind CHECK ((analysis_job_id IS NULL) = (analysis_kind IS NULL)),
    CONSTRAINT ck_relational_payloads_fingerprint CHECK (
        (public_session_id IS NULL AND public_fingerprint IS NULL)
        OR (public_session_id IS NOT NULL AND public_fingerprint IS NOT NULL AND octet_length(public_fingerprint) = 32)
    ),
    UNIQUE (public_session_id, id),
    UNIQUE (public_session_id, public_fingerprint),
    UNIQUE (analysis_job_id, analysis_kind)
);

CREATE TABLE relational_payload_nodes (
    payload_id BIGINT NOT NULL REFERENCES relational_payloads(id) ON DELETE CASCADE,
    node_no INTEGER NOT NULL CHECK (node_no > 0),
    parent_no INTEGER,
    member_name TEXT,
    item_index INTEGER CHECK (item_index >= 0),
    value_kind TEXT NOT NULL CHECK (value_kind IN ('object', 'array', 'null', 'string', 'number', 'boolean')),
    text_value TEXT,
    number_value NUMERIC,
    boolean_value BOOLEAN,
    PRIMARY KEY (payload_id, node_no),
    FOREIGN KEY (payload_id, parent_no) REFERENCES relational_payload_nodes(payload_id, node_no),
    CONSTRAINT ck_payload_node_position CHECK (
        (node_no = 1 AND parent_no IS NULL AND num_nonnulls(member_name, item_index) = 0)
        OR (node_no > 1 AND parent_no IS NOT NULL AND parent_no < node_no AND num_nonnulls(member_name, item_index) = 1)
    ),
    CONSTRAINT ck_payload_node_string CHECK ((value_kind = 'string') = (text_value IS NOT NULL)),
    CONSTRAINT ck_payload_node_number CHECK ((value_kind = 'number') = (number_value IS NOT NULL)),
    CONSTRAINT ck_payload_node_boolean CHECK ((value_kind = 'boolean') = (boolean_value IS NOT NULL))
);

CREATE FUNCTION relational_member_fingerprint(member_name TEXT)
RETURNS BYTEA LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT sha256(convert_to(member_name, 'UTF8'));
$$;

CREATE UNIQUE INDEX uq_payload_object_member
    ON relational_payload_nodes(payload_id, parent_no, relational_member_fingerprint(member_name))
    WHERE member_name IS NOT NULL;
CREATE UNIQUE INDEX uq_payload_array_item
    ON relational_payload_nodes(payload_id, parent_no, item_index)
    WHERE item_index IS NOT NULL;
CREATE INDEX idx_payload_children ON relational_payload_nodes(payload_id, parent_no, node_no);

ALTER TABLE interview_sessions
    ADD CONSTRAINT fk_session_public_payload
        FOREIGN KEY (id, public_payload_id) REFERENCES relational_payloads(public_session_id, id);
ALTER TABLE interview_commands
    ADD CONSTRAINT fk_command_public_payload
        FOREIGN KEY (session_id, response_payload_id) REFERENCES relational_payloads(public_session_id, id);

CREATE FUNCTION store_relational_payload_nodes(target BIGINT, payload JSONB)
RETURNS VOID LANGUAGE sql AS $$
    WITH RECURSIVE expanded(path, member_name, item_index, item) AS (
        SELECT ARRAY[]::integer[], NULL::text, NULL::integer, payload
        UNION ALL
        SELECT array_append(parent.path, child.position::integer), child.member_name, child.item_index, child.item
        FROM expanded parent
        CROSS JOIN LATERAL (
            SELECT k.key, NULL::integer, k.position, k.value
            FROM jsonb_each(CASE WHEN jsonb_typeof(parent.item) = 'object' THEN parent.item END)
                WITH ORDINALITY AS k(key, value, position)
            UNION ALL
            SELECT NULL::text, (a.position - 1)::integer, a.position, a.value
            FROM jsonb_array_elements(CASE WHEN jsonb_typeof(parent.item) = 'array' THEN parent.item END)
                WITH ORDINALITY AS a(value, position)
        ) AS child(member_name, item_index, position, item)
    ), numbered AS MATERIALIZED (
        SELECT *, row_number() OVER (ORDER BY path)::integer AS node_no FROM expanded
    )
    INSERT INTO relational_payload_nodes (
        payload_id, node_no, parent_no, member_name, item_index,
        value_kind, text_value, number_value, boolean_value
    )
    SELECT target, n.node_no, p.node_no, n.member_name, n.item_index, jsonb_typeof(n.item),
        CASE WHEN jsonb_typeof(n.item) = 'string' THEN n.item #>> '{}' END,
        CASE WHEN jsonb_typeof(n.item) = 'number' THEN n.item::numeric END,
        CASE WHEN jsonb_typeof(n.item) = 'boolean' THEN n.item::boolean END
    FROM numbered n
    LEFT JOIN numbered p ON n.node_no > 1 AND p.path = n.path[1:cardinality(n.path) - 1];
$$;

CREATE FUNCTION read_relational_payload(target BIGINT, root INTEGER DEFAULT 1)
RETURNS JSONB LANGUAGE sql STABLE STRICT AS $$
    WITH RECURSIVE tree AS (
        SELECT n.*, ARRAY[]::bigint[] AS path, false AS is_child
        FROM relational_payload_nodes n WHERE n.payload_id = target AND n.node_no = root
        UNION ALL
        SELECT n.*, array_append(p.path, COALESCE(n.item_index, n.node_no)::bigint), true
        FROM tree p
        JOIN relational_payload_nodes n ON n.payload_id = target AND n.parent_no = p.node_no
    ), ordered AS (
        SELECT *, row_number() OVER (PARTITION BY parent_no ORDER BY path) AS sibling_no FROM tree
    ), tokens AS (
        SELECT path,
            (CASE WHEN is_child AND sibling_no > 1 THEN ',' ELSE '' END)
            || (CASE WHEN is_child AND member_name IS NOT NULL THEN to_jsonb(member_name)::text || ':' ELSE '' END)
            || CASE value_kind
                WHEN 'object' THEN '{' WHEN 'array' THEN '[' WHEN 'null' THEN 'null'
                WHEN 'string' THEN to_jsonb(text_value)::text WHEN 'number' THEN number_value::text
                WHEN 'boolean' THEN boolean_value::text END AS token
        FROM ordered
        UNION ALL
        SELECT array_append(path, 2147483648::bigint), CASE value_kind WHEN 'object' THEN '}' ELSE ']' END
        FROM ordered WHERE value_kind IN ('object', 'array')
    )
    SELECT string_agg(token, '' ORDER BY path)::jsonb FROM tokens;
$$;

CREATE FUNCTION find_relational_payload_member(target BIGINT, member_path TEXT[])
RETURNS INTEGER LANGUAGE sql STABLE STRICT AS $$
    WITH RECURSIVE members(node_no, depth) AS (
        SELECT 1, 0
        UNION ALL
        SELECT n.node_no, m.depth + 1
        FROM members m JOIN relational_payload_nodes n
            ON n.payload_id = target AND n.parent_no = m.node_no
            AND relational_member_fingerprint(n.member_name) = relational_member_fingerprint(member_path[m.depth + 1])
            AND n.member_name = member_path[m.depth + 1]
        WHERE m.depth < cardinality(member_path)
    )
    SELECT node_no FROM members WHERE depth = cardinality(member_path);
$$;

CREATE FUNCTION read_relational_member_text(target BIGINT, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(target, find_relational_payload_member(target, member_path)) #>> '{}';
$$;

CREATE FUNCTION read_interview_snapshot(target UUID)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id)::text FROM relational_payloads WHERE snapshot_session_id = target;
$$;

CREATE FUNCTION read_interview_snapshot_member(target UUID, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id, find_relational_payload_member(id, member_path))::text
    FROM relational_payloads WHERE snapshot_session_id = target;
$$;

CREATE FUNCTION store_interview_public_payload(target UUID, payload JSONB)
RETURNS BIGINT LANGUAGE plpgsql AS $$
DECLARE
    stored BIGINT;
    fingerprint BYTEA := sha256(convert_to(payload::text, 'UTF8'));
BEGIN
    INSERT INTO relational_payloads (public_session_id, public_fingerprint) VALUES (target, fingerprint)
    ON CONFLICT (public_session_id, public_fingerprint) DO NOTHING RETURNING id INTO stored;
    IF FOUND THEN
        PERFORM store_relational_payload_nodes(stored, payload);
    ELSE
        SELECT id INTO STRICT stored FROM relational_payloads
        WHERE public_session_id = target AND public_fingerprint = fingerprint;
        IF read_relational_payload(stored) IS DISTINCT FROM payload THEN
            RAISE EXCEPTION 'Public payload fingerprint collision for session %', target;
        END IF;
    END IF;
    RETURN stored;
END;
$$;

CREATE FUNCTION store_interview_payloads(target UUID, snapshot JSONB, visible JSONB)
RETURNS BIGINT LANGUAGE plpgsql AS $$
DECLARE
    private_id BIGINT;
    public_id BIGINT;
    previous_id BIGINT;
BEGIN
    IF jsonb_typeof(snapshot) <> 'object' OR jsonb_typeof(visible) <> 'object' THEN
        RAISE EXCEPTION 'Interview state must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    SELECT public_payload_id INTO STRICT previous_id FROM interview_sessions WHERE id = target FOR UPDATE;
    IF snapshot IS NOT NULL THEN
        DELETE FROM relational_payloads WHERE snapshot_session_id = target;
        INSERT INTO relational_payloads (snapshot_session_id) VALUES (target) RETURNING id INTO private_id;
        PERFORM store_relational_payload_nodes(private_id, snapshot);
    END IF;
    IF visible IS NULL THEN
        RETURN previous_id;
    END IF;

    public_id := store_interview_public_payload(target, visible);
    UPDATE interview_sessions SET public_payload_id = public_id WHERE id = target;
    IF previous_id IS DISTINCT FROM public_id THEN
        DELETE FROM relational_payloads p WHERE p.id = previous_id AND NOT EXISTS (
            SELECT 1 FROM interview_commands c WHERE c.session_id = target AND c.response_payload_id = p.id
        );
    END IF;
    RETURN public_id;
END;
$$;

CREATE FUNCTION store_audit_detail_payload(target BIGINT, payload JSONB)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE
    stored BIGINT;
BEGIN
    IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'Audit details must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    IF payload = '{}'::jsonb THEN
        RETURN;
    END IF;
    INSERT INTO relational_payloads (audit_id) VALUES (target) RETURNING id INTO stored;
    PERFORM store_relational_payload_nodes(stored, payload);
END;
$$;

CREATE FUNCTION read_audit_detail_payload(target BIGINT)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT COALESCE((SELECT read_relational_payload(id)::text FROM relational_payloads WHERE audit_id = target), '{}');
$$;

CREATE FUNCTION read_audit_detail_member_text(target BIGINT, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_member_text(id, member_path) FROM relational_payloads WHERE audit_id = target;
$$;

CREATE FUNCTION store_skill_gap_payload(target UUID, kind TEXT, payload JSONB)
RETURNS VOID LANGUAGE plpgsql STRICT AS $$
DECLARE
    stored BIGINT;
BEGIN
    IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'Analysis payload must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    DELETE FROM relational_payloads WHERE analysis_job_id = target AND analysis_kind = kind;
    INSERT INTO relational_payloads (analysis_job_id, analysis_kind) VALUES (target, kind) RETURNING id INTO stored;
    PERFORM store_relational_payload_nodes(stored, payload);
END;
$$;

CREATE FUNCTION read_skill_gap_payload(target UUID, kind TEXT)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id)::text
    FROM relational_payloads WHERE analysis_job_id = target AND analysis_kind = kind;
$$;

CREATE FUNCTION validate_relational_payload_edges()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM inserted_nodes GROUP BY payload_id HAVING min(node_no) <> 1
    ) THEN
        RAISE EXCEPTION 'Payload nodes must be inserted together with their root'
            USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (
        SELECT 1 FROM inserted_nodes child
        JOIN relational_payload_nodes parent
            ON (parent.payload_id, parent.node_no) = (child.payload_id, child.parent_no)
        WHERE parent.value_kind <> CASE WHEN child.member_name IS NOT NULL THEN 'object' ELSE 'array' END
    ) OR EXISTS (
        SELECT 1 FROM inserted_nodes WHERE item_index IS NOT NULL GROUP BY payload_id, parent_no
        HAVING min(item_index) <> 0 OR max(item_index)::bigint <> count(*) - 1
    ) THEN
        RAISE EXCEPTION 'Payload children must match their container and array positions must be contiguous'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION require_payload_root()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    stored_fingerprint BYTEA;
BEGIN
    SELECT public_fingerprint INTO stored_fingerprint FROM relational_payloads WHERE id = NEW.id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM relational_payload_nodes WHERE payload_id = NEW.id AND node_no = 1)
        OR (stored_fingerprint IS NOT NULL AND stored_fingerprint IS DISTINCT FROM
            sha256(convert_to(read_relational_payload(NEW.id)::text, 'UTF8'))) THEN
        RAISE EXCEPTION 'Payload root or fingerprint is invalid'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION reject_payload_header_update()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Stored payload ownership and fingerprint are immutable'
        USING ERRCODE = 'check_violation';
END;
$$;

CREATE FUNCTION reject_payload_node_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' OR EXISTS (SELECT 1 FROM relational_payloads WHERE id = OLD.payload_id) THEN
        RAISE EXCEPTION 'Stored payload nodes are immutable'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER validate_relational_payload_edges
    AFTER INSERT ON relational_payload_nodes REFERENCING NEW TABLE AS inserted_nodes
    FOR EACH STATEMENT EXECUTE FUNCTION validate_relational_payload_edges();
CREATE CONSTRAINT TRIGGER require_payload_root_on_create
    AFTER INSERT ON relational_payloads DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_payload_root();
CREATE TRIGGER reject_payload_header_update
    BEFORE UPDATE ON relational_payloads
    FOR EACH ROW EXECUTE FUNCTION reject_payload_header_update();
CREATE TRIGGER reject_payload_node_change
    BEFORE UPDATE OR DELETE ON relational_payload_nodes
    FOR EACH ROW EXECUTE FUNCTION reject_payload_node_change();

-- Initial data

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

INSERT INTO ai_runtime_configuration (id) VALUES (1);
