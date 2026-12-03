-- V2: Application Profiles, CV-JD Analysis, Unified Rubrics/Blueprints, and HR Rules (11 tables)

CREATE TABLE application_profiles (
    id UUID PRIMARY KEY,
    resume_id UUID NOT NULL REFERENCES resumes(id),
    jd_id UUID NOT NULL REFERENCES job_descriptions(id),
    title VARCHAR(200) NOT NULL,
    company VARCHAR(200),
    role_title VARCHAR(255) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('DRAFT', 'ACTIVE')),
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
    hr_shared_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    hr_withdrawn_at TIMESTAMPTZ,
    hr_assignee_id UUID REFERENCES users(id) ON DELETE SET NULL,
    hr_assigned_by UUID REFERENCES users(id) ON DELETE SET NULL,
    hr_assigned_at TIMESTAMPTZ,
    hr_decision VARCHAR(24) CHECK (hr_decision IN ('NEXT_ROUND', 'MORE_ASSESSMENT', 'STOP')),
    hr_decision_reason TEXT,
    hr_decided_by UUID REFERENCES users(id) ON DELETE SET NULL,
    hr_decided_at TIMESTAMPTZ,
    hr_criteria_revision INTEGER NOT NULL DEFAULT 0,
    hr_applied_version INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    deleted_at TIMESTAMPTZ,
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
CREATE INDEX idx_application_profiles_hr_queue
    ON application_profiles(hr_shared_at DESC, id) WHERE hr_withdrawn_at IS NULL AND deleted_at IS NULL;

CREATE FUNCTION application_profile_owner(target UUID)
RETURNS UUID LANGUAGE sql STABLE STRICT AS $$
    SELECT r.user_id FROM application_profiles p JOIN resumes r ON r.id = p.resume_id WHERE p.id = target;
$$;

CREATE FUNCTION guard_application_profile_document_owners()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    cv_owner UUID;
    jd_owner UUID;
BEGIN
    SELECT user_id INTO cv_owner FROM resumes WHERE id = NEW.resume_id FOR SHARE;
    SELECT user_id INTO jd_owner FROM job_descriptions WHERE id = NEW.jd_id FOR SHARE;
    IF cv_owner IS NULL OR jd_owner IS NULL OR cv_owner <> jd_owner THEN
        RAISE EXCEPTION 'The CV and job description must belong to the same user'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND cv_owner IS DISTINCT FROM resume_owner(OLD.resume_id) THEN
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
    DELETE FROM application_profiles p USING resumes r WHERE r.id = p.resume_id AND r.user_id = OLD.id;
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
    hr_finding VARCHAR(28) CHECK (hr_finding IN ('SUFFICIENT', 'VERIFY', 'REANALYZE')),
    hr_reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    hr_reviewed_at TIMESTAMPTZ,
    CONSTRAINT uq_profile_skills_profile_code UNIQUE (application_profile_id, skill_code),
    CONSTRAINT fk_profile_skills_matched_cv_profile
        FOREIGN KEY (application_profile_id, matched_cv_skill_id)
        REFERENCES profile_cv_skills(application_profile_id, id) ON DELETE SET NULL (matched_cv_skill_id),
    CONSTRAINT ck_profile_skills_hr_review CHECK (
        (hr_finding IS NULL) = (hr_reviewed_at IS NULL)
        AND (hr_reviewed_by IS NULL OR hr_finding IS NOT NULL)
    )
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
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0)
);

CREATE INDEX idx_profile_skill_tasks_skill_order ON profile_skill_tasks(profile_skill_id, sort_order, id);

CREATE FUNCTION require_profile_analysis_header()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM application_profiles
    WHERE id = NEW.application_profile_id AND analysis_analyzed_at IS NOT NULL FOR SHARE;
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

-- Unified Rubric & Blueprint Objectives (replaces profile_objectives + profile_blueprint_objectives).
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
    CONSTRAINT uq_profile_objectives_profile_order UNIQUE (application_profile_id, sort_order),
    CONSTRAINT uq_profile_objectives_profile_code UNIQUE (application_profile_id, objective_code)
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

-- Unified Rubric & Blueprint Criteria (replaces profile_criteria + profile_blueprint_criteria).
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
        'TASK_EVIDENCE', 'TASK_OUTCOME',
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
        OR (kind IN ('TASK_EVIDENCE', 'TASK_OUTCOME') AND skill_task_id IS NOT NULL)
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

CREATE FUNCTION store_profile_blueprint_if_absent(target UUID, payload JSONB)
RETURNS INTEGER LANGUAGE plpgsql AS $$
BEGIN
    UPDATE application_profiles
    SET blueprint_has_objectives = jsonb_typeof(payload->'objectives') IS NOT DISTINCT FROM 'array'
    WHERE id = target AND blueprint_has_objectives IS NULL;
    IF NOT FOUND THEN
        RETURN 0;
    END IF;

    INSERT INTO profile_objectives (
        id, application_profile_id, sort_order, objective_code, requirement_code, skill_code, claim,
        requirement_kind, target_depth, depth_basis, depth_rationale, extension_depth, estimated_seconds,
        rubric_fingerprint, criteria_present, modes_present, depth_spans_present, jd_spans_present
    )
    SELECT gen_random_uuid(), target, (pos - 1)::integer, obj->>'objective_id', obj->>'requirement_id',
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
    JOIN profile_objectives po ON po.application_profile_id = target AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'criteria', 'null'::jsonb)) WITH ORDINALITY AS c(crit, pos);

    INSERT INTO profile_blueprint_modes (profile_objective_id, mode_index, mode, criterion_indices_present)
    SELECT po.id, (m.pos - 1)::integer, mode_data->>'mode',
        jsonb_typeof(mode_data->'criterion_indices') IS NOT DISTINCT FROM 'array'
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos);

    INSERT INTO profile_blueprint_mode_criteria (profile_objective_id, mode_index, criterion_index, position)
    SELECT po.id, (m.pos - 1)::integer, criterion_index::integer, c.pos::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(mode_data->'criterion_indices', 'null'::jsonb)) WITH ORDINALITY AS c(criterion_index, pos);

    INSERT INTO profile_evidence_texts (id, profile_objective_id, kind, content, sort_order)
    SELECT gen_random_uuid(), po.id, span.kind, s.content, (s.pos - 1)::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL (VALUES ('OBJECTIVE_DEPTH', obj->'depth_evidence_spans'), ('OBJECTIVE_JD', obj->'jd_evidence_spans'))
        AS span(kind, values_json)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(span.values_json, 'null'::jsonb)) WITH ORDINALITY AS s(content, pos);

    RETURN 1;
END;
$$;

CREATE FUNCTION read_profile_blueprint(target UUID)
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
        FROM profile_objectives o WHERE o.application_profile_id = b.id
    ), '[]'::jsonb)) ELSE '{}'::jsonb END
    FROM application_profiles b WHERE b.id = target AND b.blueprint_has_objectives IS NOT NULL;
$$;

CREATE TABLE hr_submission_rules (
    profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    rule_set TEXT NOT NULL CHECK (rule_set IN ('DRAFT', 'APPLIED')),
    skill_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position > 0),
    required NUMERIC NOT NULL CHECK (required BETWEEN 1 AND 5),
    weight NUMERIC NOT NULL CHECK (weight BETWEEN 0 AND 1),
    when_missing TEXT NOT NULL CHECK (when_missing IN ('VERIFY', 'NONE')),
    PRIMARY KEY (profile_id, rule_set, skill_id),
    UNIQUE (profile_id, rule_set, position)
);

CREATE FUNCTION replace_hr_submission_rules(target UUID, selected_set TEXT, payload JSONB)
RETURNS VOID LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM hr_submission_rules WHERE profile_id = target AND rule_set = selected_set;
    INSERT INTO hr_submission_rules (profile_id, rule_set, skill_id, position, required, weight, when_missing)
    SELECT target, selected_set, rule->>'skillId', pos, (rule->>'required')::numeric,
           (rule->>'weight')::numeric, rule->>'whenMissing'
    FROM jsonb_array_elements(payload) WITH ORDINALITY AS rows(rule, pos);
END;
$$;

CREATE FUNCTION read_hr_submission_rules(target UUID, selected_set TEXT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT COALESCE(jsonb_agg(jsonb_build_object(
        'skillId', skill_id, 'required', required, 'weight', weight, 'whenMissing', when_missing
    ) ORDER BY position), '[]'::jsonb)
    FROM hr_submission_rules WHERE profile_id = target AND rule_set = selected_set;
$$;

CREATE FUNCTION save_hr_submission_rules(target UUID, payload JSONB, publish BOOLEAN)
RETURNS VOID LANGUAGE plpgsql AS $$
BEGIN
    UPDATE application_profiles
    SET hr_criteria_revision = hr_criteria_revision + 1,
        hr_applied_version = hr_applied_version + CASE WHEN publish THEN 1 ELSE 0 END
    WHERE id = target;
    IF FOUND THEN
        PERFORM replace_hr_submission_rules(target, 'DRAFT', payload);
        IF publish THEN
            PERFORM replace_hr_submission_rules(target, 'APPLIED', payload);
        END IF;
    END IF;
END;
$$;
