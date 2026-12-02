CREATE TABLE hr_submissions (
    profile_id UUID PRIMARY KEY REFERENCES application_profiles(id) ON DELETE CASCADE,
    shared_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    withdrawn_at TIMESTAMPTZ,
    assignee_id UUID REFERENCES users(id) ON DELETE SET NULL,
    assigned_by UUID REFERENCES users(id) ON DELETE SET NULL,
    assigned_at TIMESTAMPTZ,
    decision VARCHAR(24) CHECK (decision IN ('NEXT_ROUND', 'MORE_ASSESSMENT', 'STOP')),
    decision_reason TEXT,
    decided_by UUID REFERENCES users(id) ON DELETE SET NULL,
    decided_at TIMESTAMPTZ,
    criteria_revision INTEGER NOT NULL DEFAULT 0,
    applied_version INTEGER NOT NULL DEFAULT 0,
    draft_rules JSONB NOT NULL DEFAULT '[]',
    applied_rules JSONB NOT NULL DEFAULT '[]',
    CHECK (jsonb_typeof(draft_rules) = 'array' AND jsonb_typeof(applied_rules) = 'array')
);

CREATE INDEX idx_hr_submissions_queue ON hr_submissions(shared_at DESC, profile_id) WHERE withdrawn_at IS NULL;

CREATE TABLE hr_skill_reviews (
    profile_id UUID NOT NULL REFERENCES hr_submissions(profile_id) ON DELETE CASCADE,
    skill_code VARCHAR(128) NOT NULL,
    finding VARCHAR(28) NOT NULL CHECK (finding IN ('SUFFICIENT', 'VERIFY', 'REANALYZE')),
    reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (profile_id, skill_code),
    FOREIGN KEY (profile_id, skill_code)
        REFERENCES profile_skills(application_profile_id, skill_code) ON DELETE CASCADE
);
