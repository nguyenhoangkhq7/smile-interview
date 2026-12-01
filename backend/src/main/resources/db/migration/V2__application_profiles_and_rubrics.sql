-- Bounded Context 2: Application Profiles & Normalized Competency Rubrics (3NF).
-- Eliminates duplicated CV/JD text columns and decomposes skill-gap + blueprint arrays into relational tables.

CREATE TABLE application_profiles (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    resume_id UUID NOT NULL,
    jd_id UUID NOT NULL,
    title VARCHAR(200) NOT NULL,
    company VARCHAR(200),
    role_title VARCHAR(255) NOT NULL,
    matching_score NUMERIC(5,4) CHECK (matching_score IS NULL OR matching_score BETWEEN 0 AND 1),
    analysis_degraded BOOLEAN NOT NULL DEFAULT FALSE,
    gap_report_json JSONB NOT NULL CHECK (jsonb_typeof(gap_report_json) = 'object'),
    blueprint_json JSONB CHECK (blueprint_json IS NULL OR jsonb_typeof(blueprint_json) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    deleted_at TIMESTAMPTZ,
    CONSTRAINT uq_application_profiles_user_and_id UNIQUE (user_id, id),
    CONSTRAINT fk_application_profiles_resume
        FOREIGN KEY (user_id, resume_id) REFERENCES resumes(user_id, id) ON DELETE NO ACTION,
    CONSTRAINT fk_application_profiles_jd
        FOREIGN KEY (user_id, jd_id) REFERENCES job_descriptions(user_id, id) ON DELETE NO ACTION
);

CREATE INDEX idx_application_profiles_user ON application_profiles(user_id, created_at DESC);
CREATE INDEX idx_application_profiles_resume ON application_profiles(resume_id);
CREATE INDEX idx_application_profiles_jd ON application_profiles(jd_id);
CREATE INDEX idx_application_profiles_deleted_at
    ON application_profiles(deleted_at)
    WHERE deleted_at IS NOT NULL;

CREATE TABLE profile_skills (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    skill_code VARCHAR(128) NOT NULL,
    skill_name VARCHAR(255) NOT NULL,
    matched_cv_skill_name VARCHAR(255),
    semantic_alignment VARCHAR(32) NOT NULL DEFAULT 'MISSING'
        CHECK (semantic_alignment IN ('MATCH', 'PARTIAL', 'MISSING')),
    required_proficiency NUMERIC(4,2),
    importance_weight NUMERIC(5,4) NOT NULL DEFAULT 0.5000
        CHECK (importance_weight BETWEEN 0 AND 1),
    is_core BOOLEAN NOT NULL GENERATED ALWAYS AS (importance_weight >= 0.7) STORED,
    priority NUMERIC(8,4),
    context_job TEXT,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details_json) = 'object'),
    sort_order INT NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT uq_profile_skills_profile_code UNIQUE (application_profile_id, skill_code)
);

CREATE INDEX idx_profile_skills_profile_order ON profile_skills(application_profile_id, sort_order, id);
CREATE INDEX idx_profile_skills_alignment ON profile_skills(semantic_alignment, skill_code);

CREATE TABLE profile_objectives (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    skill_code VARCHAR(128) NOT NULL,
    objective_code VARCHAR(128) NOT NULL,
    claim TEXT NOT NULL,
    target_depth SMALLINT NOT NULL CHECK (target_depth BETWEEN 1 AND 4),
    extension_depth SMALLINT CHECK (extension_depth IS NULL OR extension_depth BETWEEN 1 AND 4),
    rubric_fingerprint VARCHAR(128),
    sort_order INT NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT uq_profile_objectives_profile_code UNIQUE (application_profile_id, objective_code),
    CONSTRAINT fk_profile_objectives_skill
        FOREIGN KEY (application_profile_id, skill_code)
        REFERENCES profile_skills(application_profile_id, skill_code) ON DELETE CASCADE
);

CREATE INDEX idx_profile_objectives_profile_order ON profile_objectives(application_profile_id, sort_order, id);
CREATE INDEX idx_profile_objectives_skill ON profile_objectives(application_profile_id, skill_code);

CREATE TABLE profile_criteria (
    id UUID PRIMARY KEY,
    profile_objective_id UUID NOT NULL REFERENCES profile_objectives(id) ON DELETE CASCADE,
    criterion_code VARCHAR(128) NOT NULL,
    description TEXT NOT NULL,
    is_essential BOOLEAN NOT NULL DEFAULT TRUE,
    at_target_anchor TEXT,
    sort_order INT NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    CONSTRAINT uq_profile_criteria_objective_code UNIQUE (profile_objective_id, criterion_code)
);

CREATE INDEX idx_profile_criteria_objective_order ON profile_criteria(profile_objective_id, sort_order, id);
