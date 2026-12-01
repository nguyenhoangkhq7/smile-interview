-- Bounded Context 5: Background Skill-Gap Queue, Web Push Notifications & Administration.

CREATE TABLE skill_gap_jobs (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    input_key VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    phase VARCHAR(32) CHECK (phase IS NULL OR phase IN ('MATCHING', 'SKILL_GAPS')),
    step VARCHAR(64),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim_token UUID,
    priority_at TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    claimed_at TIMESTAMPTZ,
    lease_until TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    failure_code VARCHAR(32),
    result_json JSONB CHECK (result_json IS NULL OR jsonb_typeof(result_json) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT fk_skill_gap_jobs_session
        FOREIGN KEY (owner_id, session_id)
        REFERENCES interview_sessions(user_id, id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX skill_gap_active_input
    ON skill_gap_jobs(session_id, owner_id, input_key)
    WHERE status IN ('PENDING', 'RUNNING');
CREATE INDEX skill_gap_jobs_ready ON skill_gap_jobs(available_at) WHERE status = 'PENDING';
CREATE INDEX skill_gap_jobs_expired ON skill_gap_jobs(lease_until) WHERE status = 'RUNNING';
CREATE INDEX idx_skill_gap_jobs_created_at ON skill_gap_jobs(created_at);
CREATE INDEX idx_skill_gap_job_history
    ON skill_gap_jobs(session_id, owner_id, input_key, created_at DESC, id DESC);
CREATE INDEX idx_skill_gap_job_priority
    ON skill_gap_jobs(priority_at)
    WHERE status = 'PENDING' AND priority_at IS NOT NULL;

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

CREATE INDEX analysis_push_due
    ON analysis_push_deliveries(available_at)
    WHERE available_at IS NOT NULL;

CREATE TABLE ai_runtime_configuration (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    revision BIGINT NOT NULL DEFAULT 0,
    settings JSONB CHECK (settings IS NULL OR jsonb_typeof(settings) = 'object'),
    credentials TEXT,
    updated_at TIMESTAMPTZ,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL
);

INSERT INTO ai_runtime_configuration(id) VALUES (1);

CREATE TABLE admin_audit_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT NOT NULL,
    peer_address VARCHAR(64),
    action VARCHAR(48) NOT NULL,
    target_type VARCHAR(32) NOT NULL,
    target_code VARCHAR(140) NOT NULL,
    summary TEXT NOT NULL,
    changes JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(changes) = 'array'),
    details JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object')
);

CREATE INDEX idx_admin_audit_recent ON admin_audit_log(occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_actor ON admin_audit_log(actor_id, occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_action ON admin_audit_log(action, occurred_at DESC, id DESC);
