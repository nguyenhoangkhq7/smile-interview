-- End-to-end assertions for the consolidated 40-table, 0-JSONB, 3NF schema (V1-V7).

DO $$
DECLARE
    table_count INTEGER;
    json_column_count INTEGER;
    u1 UUID := gen_random_uuid();
    u2 UUID := gen_random_uuid();
    r1 UUID := gen_random_uuid();
    r2 UUID := gen_random_uuid();
    jd1 UUID := gen_random_uuid();
    p1 UUID := gen_random_uuid();
    s1 UUID := gen_random_uuid();
    cv_skill_id UUID := gen_random_uuid();
    skill_id UUID := gen_random_uuid();
    task_id UUID := gen_random_uuid();
    cond_id UUID := gen_random_uuid();
    plan_id BIGINT;
    study_task_id BIGINT;
    drill_id UUID := gen_random_uuid();
    audit_id BIGINT;
    stored_payload_id BIGINT;
    saved_rev INTEGER;
    blueprint_in JSONB := '{
        "objectives": [
            {
                "objective_id": "sql-opt",
                "skill_id": "sql",
                "claim": "Optimize slow SQL queries",
                "target_depth": 3,
                "rubric_fingerprint": "fp-1",
                "criteria": [
                    {
                        "criterion_id": "c1",
                        "description": "Read execution plan",
                        "essential": true,
                        "at_target": "Uses EXPLAIN ANALYZE",
                        "expected_evidence": "Uses EXPLAIN ANALYZE"
                    }
                ],
                "suitable_modes": [
                    {"mode": "DEBUGGING", "criterion_indices": [0]}
                ],
                "depth_evidence_spans": ["3+ years SQL tuning"],
                "jd_evidence_spans": ["Optimize PostgreSQL queries"]
            }
        ]
    }'::jsonb;
BEGIN
    -- 1. Verify exact table count (40) and zero JSON/JSONB columns in base tables.
    SELECT count(*) INTO table_count
    FROM information_schema.tables
    WHERE table_schema = current_schema() AND table_type = 'BASE TABLE';
    IF table_count <> 40 THEN
        RAISE EXCEPTION 'Expected 40 business tables, got %', table_count;
    END IF;

    SELECT count(*) INTO json_column_count
    FROM information_schema.columns c
    JOIN information_schema.tables t USING (table_schema, table_name)
    WHERE t.table_schema = current_schema()
      AND t.table_type = 'BASE TABLE'
      AND c.data_type IN ('json', 'jsonb');
    IF json_column_count <> 0 THEN
        RAISE EXCEPTION 'Expected 0 JSON/JSONB columns in base tables, got %', json_column_count;
    END IF;

    -- 2. Verify users, documents, and cross-owner profile guard.
    INSERT INTO users(id, username, email, password_hash, role) VALUES
        (u1, 'Candidate One', 'c1@test.local', 'hash', 'USER'),
        (u2, 'HR Reviewer', 'hr1@test.local', 'hash', 'HR');
    INSERT INTO resumes(id, user_id, file_name, raw_text, is_default) VALUES
        (r1, u1, 'cv1.pdf', 'PostgreSQL', TRUE),
        (r2, u2, 'cv2.pdf', 'Java', TRUE);
    INSERT INTO job_descriptions(id, user_id, title, raw_text) VALUES
        (jd1, u1, 'Backend', 'SQL tuning');

    BEGIN
        INSERT INTO application_profiles(id, resume_id, jd_id, title, role_title)
        VALUES (gen_random_uuid(), r2, jd1, 'Cross owner', 'Backend');
        RAISE EXCEPTION 'Cross-owner profile should have been rejected';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    INSERT INTO application_profiles(id, resume_id, jd_id, title, role_title)
    VALUES (p1, r1, jd1, 'Backend Role', 'Backend Engineer');

    -- 3. Verify analysis header guard & unified profile_evidence_texts constraints.
    BEGIN
        INSERT INTO profile_cv_skills(id, application_profile_id, skill_code)
        VALUES (cv_skill_id, p1, 'sql');
        RAISE EXCEPTION 'Analysis child without report header should fail';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    UPDATE application_profiles
    SET analysis_matching_score = 0.8000, analysis_degraded = FALSE,
        analysis_runtime_revision = 1, analysis_analyzed_at = clock_timestamp()
    WHERE id = p1;

    INSERT INTO profile_cv_skills(id, application_profile_id, skill_code, skill_name)
    VALUES (cv_skill_id, p1, 'sql', 'SQL');
    INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, matched_cv_skill_id, hr_finding, hr_reviewed_by, hr_reviewed_at)
    VALUES (skill_id, p1, 'sql', 'SQL', cv_skill_id, 'SUFFICIENT', u2, clock_timestamp());
    INSERT INTO profile_skill_tasks(id, profile_skill_id, task_code)
    VALUES (task_id, skill_id, 't1');
    INSERT INTO profile_eligibility_conditions(id, application_profile_id, condition_code, condition_type, priority, jd_quote, status, reason)
    VALUES (cond_id, p1, 'E1', 'experience', 'required', '2 years', 'met', 'Met');

    INSERT INTO profile_evidence_texts(id, cv_skill_id, kind, content, sort_order) VALUES (gen_random_uuid(), cv_skill_id, 'CV_SKILL', 'CV SQL span', 0);
    INSERT INTO profile_evidence_texts(id, profile_skill_id, kind, content, sort_order) VALUES (gen_random_uuid(), skill_id, 'SKILL_JD', 'JD SQL span', 0);
    INSERT INTO profile_evidence_texts(id, eligibility_condition_id, kind, content, sort_order) VALUES (gen_random_uuid(), cond_id, 'ELIGIBILITY_CV', '3 years exp', 0);
    INSERT INTO profile_evidence_texts(id, skill_task_id, kind, content, sort_order) VALUES (gen_random_uuid(), task_id, 'TASK_EVIDENCE', 'Tune queries', 0);
    INSERT INTO profile_evidence_texts(id, skill_task_id, kind, content, sort_order) VALUES (gen_random_uuid(), task_id, 'TASK_OUTCOME', 'Lower p95', 0);

    BEGIN
        INSERT INTO profile_evidence_texts(id, profile_skill_id, cv_skill_id, kind, content)
        VALUES (gen_random_uuid(), skill_id, cv_skill_id, 'SKILL_JD', 'Invalid dual owner');
        RAISE EXCEPTION 'Dual-owner evidence text should have been rejected';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- 4. Verify unified rubric/blueprint round-trip & expected_evidence compaction.
    IF store_profile_blueprint_if_absent(p1, blueprint_in) <> 1 THEN
        RAISE EXCEPTION 'Blueprint insert should return 1';
    END IF;
    IF store_profile_blueprint_if_absent(p1, blueprint_in) <> 0 THEN
        RAISE EXCEPTION 'Second blueprint insert should return 0';
    END IF;
    IF read_profile_blueprint(p1) IS DISTINCT FROM blueprint_in THEN
        RAISE EXCEPTION 'Blueprint round-trip mismatch: %', read_profile_blueprint(p1);
    END IF;
    IF EXISTS (
        SELECT 1 FROM profile_criteria c
        JOIN profile_objectives o ON o.id = c.profile_objective_id
        WHERE o.application_profile_id = p1 AND c.expected_evidence_override IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Duplicate expected_evidence should have been compacted to NULL';
    END IF;

    -- 5. Verify HR rules on unified application_profiles.
    PERFORM save_hr_submission_rules(p1, '[{"skillId":"sql","required":4,"weight":0.8,"whenMissing":"VERIFY"}]'::jsonb, TRUE);
    IF (SELECT hr_criteria_revision FROM application_profiles WHERE id = p1) <> 1
        OR (SELECT hr_applied_version FROM application_profiles WHERE id = p1) <> 1 THEN
        RAISE EXCEPTION 'HR revision counters did not increment';
    END IF;

    -- 6. Verify unified interview_configurations (session + system presets + recheck).
    INSERT INTO interview_sessions(id, application_profile_id, attempt_number, status)
    VALUES (s1, p1, 1, 'IN_PROGRESS');
    PERFORM store_interview_configuration(
        '{"interaction_mode":"TEXT","session_purpose":"RECHECK","max_questions":5,"duration_seconds":600,"max_questions_per_objective":2,"focus_skill_ids":["sql"],"recheck":{"taskId":10,"checklistItemId":20}}'::jsonb,
        s1
    );
    IF (read_interview_session_configuration(s1)::jsonb #>> '{recheck,checklistItemId}')::bigint <> 20 THEN
        RAISE EXCEPTION 'Session configuration recheck round-trip failed';
    END IF;

    saved_rev := save_system_interview_preset('coding', 0, '{"interaction_mode":"TEXT","session_purpose":"ASSESSMENT","max_questions":8,"duration_seconds":1800,"max_questions_per_objective":3}'::jsonb);
    IF saved_rev <> 1 THEN
        RAISE EXCEPTION 'Expected initial system preset revision 1, got %', saved_rev;
    END IF;
    IF save_system_interview_preset('coding', 0, '{"max_questions":9}'::jsonb) IS NOT NULL THEN
        RAISE EXCEPTION 'Duplicate initial preset insert should fail with NULL';
    END IF;
    saved_rev := save_system_interview_preset('coding', 1, '{"interaction_mode":"VOICE","session_purpose":"ASSESSMENT","max_questions":10,"duration_seconds":1800,"max_questions_per_objective":3}'::jsonb);
    IF saved_rev <> 2 THEN
        RAISE EXCEPTION 'Expected updated system preset revision 2, got %', saved_rev;
    END IF;

    -- 7. Verify study drills + selection submission guard.
    INSERT INTO study_plans(application_profile_id, title) VALUES (p1, 'Plan') RETURNING id INTO plan_id;
    INSERT INTO study_tasks(plan_id, title) VALUES (plan_id, 'SQL Task') RETURNING id INTO study_task_id;
    INSERT INTO study_drill_attempts(id, task_id, skill, objective, source_excerpt, exercise_kind)
    VALUES (drill_id, study_task_id, 'sql', 'Read EXPLAIN', 'Seq Scan', 'LOG');
    PERFORM store_study_drill_exercise(drill_id, '{"questions":[{"prompt":"Q1","choices":["A","B"],"correct":0,"explanation":"Because"}],"checklist":["Check plan"]}'::jsonb);
    UPDATE study_drill_attempts SET submitted_at = now(), score = 1 WHERE id = drill_id;
    PERFORM store_study_drill_answer(drill_id, '{"choices":[0],"reflection":"Clear"}'::jsonb);
    IF read_study_drill_answer(drill_id) IS DISTINCT FROM '{"choices":[0],"reflection":"Clear"}'::jsonb THEN
        RAISE EXCEPTION 'Drill answer round-trip failed';
    END IF;

    -- 8. Verify relational_payloads round-trip & immutability.
    stored_payload_id := store_interview_payloads(s1, '{"state_version":1,"items":[1,2]}'::jsonb, '{"public":true}'::jsonb);
    IF read_interview_snapshot(s1)::jsonb IS DISTINCT FROM '{"state_version":1,"items":[1,2]}'::jsonb THEN
        RAISE EXCEPTION 'Interview snapshot round-trip failed';
    END IF;
    INSERT INTO admin_audit_log(actor_id, actor_name, action, target_code, summary)
    VALUES (u2, 'HR Reviewer', 'UPDATE_PRESET', 'coding', 'Updated preset') RETURNING id INTO audit_id;
    PERFORM store_audit_detail_payload(audit_id, '{"preset":"coding","revision":2}'::jsonb);
    IF read_audit_detail_member_text(audit_id, ARRAY['preset']) <> 'coding' THEN
        RAISE EXCEPTION 'Audit detail payload round-trip failed';
    END IF;
    BEGIN
        UPDATE relational_payload_nodes SET text_value = 'tampered' WHERE payload_id = stored_payload_id;
        RAISE EXCEPTION 'Immutability trigger should block payload node updates';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
END;
$$;
