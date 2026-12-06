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
