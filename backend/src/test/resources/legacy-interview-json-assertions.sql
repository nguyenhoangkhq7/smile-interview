DO $$
BEGIN
    IF (SELECT details_json FROM profile_skills WHERE id = 'a0000000-0000-0000-0000-000000000005')
        IS DISTINCT FROM '{"job_tasks":[{"task_id":"first","evidence_spans":["Troubleshoot timeouts"]},
                                        {"task_id":"second","evidence_spans":["Fix retries"]}],
                           "matched_cv_skill_id":"http"}'::jsonb THEN
        RAISE EXCEPTION 'Legacy task cleanup must preserve IDs, excerpts and array order';
    END IF;

    IF (SELECT blueprint_json FROM application_profiles WHERE id = 'a0000000-0000-0000-0000-000000000004')
        IS DISTINCT FROM '{"objectives":[
            {"objective_id":"first","claim":"Diagnose timeouts","rubric_fingerprint":"keep-me",
             "criteria":[{"criterion_id":"first:c1","description":"Check logs",
                          "at_target":"Identify cause","expected_evidence":"Identify cause"},
                         {"criterion_id":"first:c2","at_target":"Check retries","expected_evidence":"Review retry logs"}],
             "suitable_modes":[{"mode":"DEBUGGING","criterion_indices":[0]},
                               {"mode":"TECHNICAL_EXPLANATION","criterion_indices":[0]}]},
            {"objective_id":"second","suitable_modes":[]},
            {"objective_id":"third","suitable_modes":[{"mode":"DESIGN"}]}
        ]}'::jsonb THEN
        RAISE EXCEPTION 'Legacy blueprint cleanup must preserve the fingerprint, rubric and array order';
    END IF;

    IF (SELECT blueprint_json FROM application_profiles WHERE id = 'a0000000-0000-0000-0000-000000000007')
        IS DISTINCT FROM '{"objectives":[{"suitable_modes":[{"mode":"DESIGN"}]}]}'::jsonb THEN
        RAISE EXCEPTION 'Legacy mode rationale must be removed even without retired objective fields';
    END IF;

    IF (SELECT snapshot_json FROM interview_sessions WHERE id = 'a0000000-0000-0000-0000-000000000006')
        IS DISTINCT FROM '{"queue":["first"]}'::jsonb THEN
        RAISE EXCEPTION 'Legacy blueprint cleanup must preserve the interview snapshot';
    END IF;
END $$;
