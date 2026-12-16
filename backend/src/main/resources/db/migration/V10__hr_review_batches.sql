-- One reviewer per batch. The frozen workbook is the authoritative sample.
CREATE TABLE ai_audit_batches (
    id uuid PRIMARY KEY,
    owner_id uuid REFERENCES users(id) ON DELETE SET NULL,
    title varchar(160) NOT NULL,
    reviewer varchar(100) NOT NULL,
    email varchar(254) NOT NULL,
    notes varchar(1200) NOT NULL,
    scope varchar(12) NOT NULL CHECK (scope IN ('BOTH','CV','INTERVIEW')),
    deadline date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    downloaded_at timestamptz,
    cancelled_at timestamptz,
    completed_at timestamptz,
    profiles integer NOT NULL,
    sessions integer NOT NULL,
    skills integer NOT NULL,
    conditions integer NOT NULL,
    turns integer NOT NULL,
    total integer NOT NULL,
    reviewed integer NOT NULL DEFAULT 0,
    revision integer NOT NULL DEFAULT 0,
    anonymized boolean NOT NULL,
    workbook bytea NOT NULL,
    documents bytea
);
CREATE INDEX ai_audit_published ON ai_audit_batches(published_at DESC);
CREATE TABLE ai_audit_access_tokens (
    batch_id uuid PRIMARY KEY REFERENCES ai_audit_batches ON DELETE CASCADE,
    nonce uuid NOT NULL,
    revoked boolean NOT NULL DEFAULT false,
    sent_at timestamptz,
    otp_hash varchar(64),
    attempts integer NOT NULL DEFAULT 0,
    session_hash varchar(64),
    expires_at timestamptz
);
CREATE TABLE ai_audit_submissions (
    batch_id uuid REFERENCES ai_audit_batches ON DELETE CASCADE,
    revision integer NOT NULL,
    actor_id uuid REFERENCES users(id) ON DELETE SET NULL,
    submitted_at timestamptz NOT NULL DEFAULT now(),
    is_final boolean NOT NULL,
    reviews jsonb NOT NULL,
    PRIMARY KEY(batch_id, revision)
);
CREATE UNIQUE INDEX ai_audit_final ON ai_audit_submissions(batch_id) WHERE is_final;
