-- Password reset OTPs and single-use reset tokens

CREATE TABLE password_reset_otps (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    otp_hash VARCHAR(64) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    attempt_count INT NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts INT NOT NULL DEFAULT 5 CHECK (max_attempts > 0),
    verified_at TIMESTAMPTZ,
    reset_token_hash VARCHAR(64) UNIQUE,
    reset_token_expires_at TIMESTAMPTZ,
    consumed_at TIMESTAMPTZ,
    invalidated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX idx_password_reset_otps_user_created
    ON password_reset_otps(user_id, created_at DESC);

CREATE INDEX idx_password_reset_otps_user_active
    ON password_reset_otps(user_id, expires_at)
    WHERE consumed_at IS NULL AND invalidated_at IS NULL;

CREATE INDEX idx_password_reset_otps_expires_at
    ON password_reset_otps(expires_at);
