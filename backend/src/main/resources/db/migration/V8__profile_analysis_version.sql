ALTER TABLE application_profiles ADD COLUMN analysis_version UUID;

UPDATE application_profiles p
SET analysis_version = COALESCE((
    SELECT j.id
    FROM skill_gap_jobs j
    JOIN relational_payloads r ON r.analysis_job_id = j.id AND r.analysis_kind = 'RESULT'
    WHERE j.application_profile_id = p.id AND j.status = 'SUCCEEDED'
        AND j.input_key = p.analysis_input_key
    ORDER BY j.finished_at DESC NULLS LAST, j.id
    LIMIT 1
), gen_random_uuid())
WHERE p.analysis_analyzed_at IS NOT NULL;
