ALTER TABLE skill_gap_jobs ADD COLUMN extraction_json JSONB
    CHECK (extraction_json IS NULL OR jsonb_typeof(extraction_json) = 'object');
