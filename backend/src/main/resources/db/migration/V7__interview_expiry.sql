ALTER TABLE interview_sessions ADD COLUMN expires_at TIMESTAMPTZ;

UPDATE interview_sessions
SET expires_at = CASE
    WHEN read_relational_member_text(public_payload_id, ARRAY['paused_remaining_seconds']) IS NOT NULL
        THEN CURRENT_TIMESTAMP + INTERVAL '10 minutes'
    ELSE read_relational_member_text(public_payload_id, ARRAY['deadline_at'])::timestamptz
END
WHERE status = 'IN_PROGRESS' AND public_payload_id IS NOT NULL;

CREATE INDEX idx_interview_sessions_expiry ON interview_sessions(expires_at, id)
    WHERE status = 'IN_PROGRESS' AND grading_due_at IS NULL AND expires_at IS NOT NULL;
