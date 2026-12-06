CREATE TABLE profile_source_checks (
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 0),
    topic TEXT NOT NULL,
    jd_quote TEXT NOT NULL,
    cv_quote TEXT,
    status TEXT NOT NULL CHECK (status IN ('CV_EVIDENCE','TRANSFERABLE','NEEDS_VERIFICATION')),
    PRIMARY KEY (application_profile_id, position)
);
