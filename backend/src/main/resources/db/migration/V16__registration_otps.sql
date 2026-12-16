-- One row per normalized email serializes sending and verifying registration codes.
CREATE TABLE registration_otps (
    email VARCHAR(254) PRIMARY KEY,
    otp_hash VARCHAR(64),
    expires_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    request_count INTEGER NOT NULL DEFAULT 0,
    window_started_at TIMESTAMPTZ
);
