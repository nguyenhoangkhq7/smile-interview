-- Bounded Context 3: Unified Interview Sessions, Turns, Objective Assessments & Evidence Ledger.
-- Merges legacy sessions + interview_runs into a single UUID-keyed table, enforces 3NF exclusivity with profiles,
-- and normalizes turns, objective assessments, and evidence items into queryable relational tables.

CREATE TABLE interview_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    application_profile_id UUID,
    attempt_number INTEGER CHECK (attempt_number IS NULL OR attempt_number > 0),
    resume_id UUID,
    jd_id UUID,
    role_title VARCHAR(255),
    status VARCHAR(32) NOT NULL DEFAULT 'NOT_STARTED'
        CHECK (status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED')),
    interaction_mode VARCHAR(16)
        CHECK (interaction_mode IS NULL OR interaction_mode IN ('TEXT', 'VOICE')),
    session_purpose VARCHAR(16) NOT NULL DEFAULT 'ASSESSMENT'
        CHECK (session_purpose IN ('ASSESSMENT', 'PRACTICE', 'RECHECK')),
    focused_question_mode VARCHAR(32)
        CHECK (focused_question_mode IS NULL OR focused_question_mode IN (
            'CODING', 'DEBUGGING', 'DESIGN', 'TECHNICAL_EXPLANATION', 'BEHAVIORAL'
        )),
    termination_reason VARCHAR(64),
    weighted_readiness_percent SMALLINT
        CHECK (weighted_readiness_percent IS NULL OR weighted_readiness_percent BETWEEN 0 AND 100),
    user_rating SMALLINT CHECK (user_rating IS NULL OR user_rating BETWEEN 1 AND 5),
    user_feedback_text TEXT,
    state_version BIGINT NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    config_json JSONB CHECK (config_json IS NULL OR jsonb_typeof(config_json) = 'object'),
    snapshot_json JSONB CHECK (snapshot_json IS NULL OR jsonb_typeof(snapshot_json) = 'object'),
    public_json JSONB CHECK (public_json IS NULL OR jsonb_typeof(public_json) = 'object'),
    grading_due_at TIMESTAMPTZ,
    grading_attempt INTEGER NOT NULL DEFAULT 0 CHECK (grading_attempt >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    CONSTRAINT uq_interview_sessions_user_and_id UNIQUE (user_id, id),
    CONSTRAINT uq_interview_sessions_profile_and_id UNIQUE (application_profile_id, id),
    CONSTRAINT uq_interview_sessions_profile_attempt UNIQUE (application_profile_id, attempt_number),
    CONSTRAINT ck_session_profile_exclusivity CHECK (
        (application_profile_id IS NULL AND attempt_number IS NULL)
        OR (application_profile_id IS NOT NULL AND attempt_number IS NOT NULL
            AND resume_id IS NULL AND jd_id IS NULL)
    ),
    CONSTRAINT fk_interview_sessions_profile
        FOREIGN KEY (user_id, application_profile_id)
        REFERENCES application_profiles(user_id, id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT fk_interview_sessions_resume
        FOREIGN KEY (user_id, resume_id)
        REFERENCES resumes(user_id, id) ON DELETE SET NULL (resume_id) DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT fk_interview_sessions_jd
        FOREIGN KEY (user_id, jd_id)
        REFERENCES job_descriptions(user_id, id) ON DELETE SET NULL (jd_id) DEFERRABLE INITIALLY DEFERRED
);

CREATE UNIQUE INDEX uq_profile_active_session
    ON interview_sessions(application_profile_id)
    WHERE application_profile_id IS NOT NULL AND status IN ('NOT_STARTED', 'IN_PROGRESS');

CREATE INDEX idx_interview_sessions_user_created ON interview_sessions(user_id, created_at DESC);
CREATE INDEX idx_interview_sessions_profile
    ON interview_sessions(application_profile_id, attempt_number DESC)
    WHERE application_profile_id IS NOT NULL;
CREATE INDEX idx_interview_sessions_resume ON interview_sessions(resume_id) WHERE resume_id IS NOT NULL;
CREATE INDEX idx_interview_sessions_jd ON interview_sessions(jd_id) WHERE jd_id IS NOT NULL;
CREATE INDEX idx_interview_sessions_started ON interview_sessions(started_at) WHERE started_at IS NOT NULL;
CREATE INDEX idx_interview_sessions_ended ON interview_sessions(ended_at) WHERE ended_at IS NOT NULL;
CREATE INDEX idx_interview_sessions_grading_due
    ON interview_sessions(grading_due_at)
    WHERE grading_due_at IS NOT NULL;

-- Temporary CV-JD skill-gap analysis cache strictly for standalone sessions before promotion to an ApplicationProfile.
CREATE TABLE session_analyses (
    session_id UUID PRIMARY KEY REFERENCES interview_sessions(id) ON DELETE CASCADE,
    input_key VARCHAR(64) NOT NULL,
    runtime_revision BIGINT NOT NULL DEFAULT 0,
    skill_gap_json JSONB NOT NULL CHECK (jsonb_typeof(skill_gap_json) = 'array'),
    gap_report_json JSONB NOT NULL CHECK (jsonb_typeof(gap_report_json) = 'object'),
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE interview_turns (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    external_turn_id VARCHAR(128) NOT NULL,
    turn_index INT NOT NULL CHECK (turn_index >= 1),
    profile_objective_id UUID REFERENCES profile_objectives(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    objective_code VARCHAR(128),
    question_mode VARCHAR(32)
        CHECK (question_mode IS NULL OR question_mode IN (
            'CODING', 'DEBUGGING', 'DESIGN', 'TECHNICAL_EXPLANATION', 'BEHAVIORAL'
        )),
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
CREATE INDEX idx_interview_turns_objective ON interview_turns(profile_objective_id) WHERE profile_objective_id IS NOT NULL;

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
CREATE INDEX idx_interview_obj_assess_objective
    ON interview_objective_assessments(profile_objective_id)
    WHERE profile_objective_id IS NOT NULL;

CREATE TABLE interview_evidences (
    id UUID PRIMARY KEY,
    turn_id UUID NOT NULL REFERENCES interview_turns(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
    profile_criterion_id UUID REFERENCES profile_criteria(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    criterion_code VARCHAR(128) NOT NULL,
    observation VARCHAR(32) NOT NULL CHECK (observation IN ('SUPPORTS', 'CONTRADICTS', 'NO_EVIDENCE')),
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
CREATE INDEX idx_interview_evidences_criterion
    ON interview_evidences(profile_criterion_id)
    WHERE profile_criterion_id IS NOT NULL;

CREATE TABLE interview_commands (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    request_id UUID NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_interview_commands_session_request UNIQUE (session_id, request_id)
);
