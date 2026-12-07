-- End-to-end assertions for the consolidated 37-table, 0-JSONB, 3NF schema.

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
                    },
                    {
                        "criterion_id": "c2",
                        "description": "Compare row estimates",
                        "essential": false,
                        "at_target": "Explains the difference",
                        "expected_evidence": "Explains the difference"
                    }
                ],
                "suitable_modes": [
                    {"mode": "DEBUGGING", "criterion_indices": [0]}
                ],
                "depth_evidence_spans": ["3+ years SQL tuning", "Read execution plan", "compare row estimates"],
                "jd_evidence_spans": ["Optimize PostgreSQL queries", "Compare row estimates"]
            }
        ]
    }'::jsonb;
BEGIN
    -- 1. Verify exact table count (37: 35 core + refresh_tokens + password_reset_otps) and zero JSON/JSONB columns in base tables.
    SELECT count(*) INTO table_count
    FROM information_schema.tables
    WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'
        AND table_name <> 'flyway_schema_history';
    IF table_count <> 37 THEN
        RAISE EXCEPTION 'Expected 37 business tables, got %', table_count;
    END IF;

    SELECT count(*) INTO json_column_count
    FROM information_schema.columns c
    JOIN information_schema.tables t USING (table_schema, table_name)
    WHERE t.table_schema = current_schema()
      AND t.table_type = 'BASE TABLE'
      AND (c.data_type IN ('json', 'jsonb') OR c.udt_name IN ('json', 'jsonb', '_json', '_jsonb'));
    IF json_column_count <> 0 THEN
        RAISE EXCEPTION 'Expected 0 JSON/JSONB columns in base tables, got %', json_column_count;
    END IF;

    -- 2. Verify users, documents, retired role rejection, and cross-owner profile guard.
    INSERT INTO users(id, username, email, password_hash, role) VALUES
        (u1, 'Candidate One', 'c1@test.local', 'hash', 'USER'),
        (u2, 'Admin Operator', 'admin1@test.local', 'hash', 'ADMIN');
    BEGIN
        INSERT INTO users(id, username, email, password_hash, role)
        VALUES (gen_random_uuid(), 'Retired HR', 'hr-retired@test.local', 'hash', 'HR');
        RAISE EXCEPTION 'Retired HR role should have been rejected';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO users(id, username, email, password_hash, role)
        VALUES (gen_random_uuid(), 'Legacy Candidate', 'cand-retired@test.local', 'hash', 'CANDIDATE');
        RAISE EXCEPTION 'Retired CANDIDATE role should have been rejected';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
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
    INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, matched_cv_skill_id)
    VALUES (skill_id, p1, 'sql', 'SQL', cv_skill_id);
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

    -- 4. Verify legacy criterion input and the target-only blueprint format.
    IF store_profile_blueprint_if_absent(p1, blueprint_in) <> 1 THEN
        RAISE EXCEPTION 'Blueprint insert should return 1';
    END IF;
    IF store_profile_blueprint_if_absent(p1, blueprint_in) <> 0 THEN
        RAISE EXCEPTION 'Second blueprint insert should return 0';
    END IF;
    IF read_profile_blueprint(p1) IS DISTINCT FROM (
        blueprint_in #- '{objectives,0,criteria,0,description}' #- '{objectives,0,criteria,1,description}'
    ) THEN
        RAISE EXCEPTION 'Blueprint round-trip mismatch: %', read_profile_blueprint(p1);
    END IF;
    IF EXISTS (
        SELECT 1 FROM profile_criteria c
        JOIN profile_objectives o ON o.id = c.profile_objective_id
        WHERE o.application_profile_id = p1 AND c.expected_evidence_override IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Duplicate expected_evidence should have been compacted to NULL';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'profile_criteria'
            AND column_name IN ('description', 'description_evidence_id')
    ) THEN
        RAISE EXCEPTION 'The retired criterion columns should have been removed';
    END IF;
    PERFORM insert_profile_blueprint_revision(p1, 0,
        '{"objectives":[{"criteria":[{"criterion_id":"legacy","description":"Describe index usage"}]}]}'::jsonb);
    IF read_profile_blueprint_revision(p1, 0) #>> '{objectives,0,criteria,0,at_target}'
        IS DISTINCT FROM 'Describe index usage' THEN
        RAISE EXCEPTION 'The only available criterion text should become the target';
    END IF;

    -- 5. Verify retired HR and study drill tables no longer exist.
    IF to_regclass('hr_stage_evaluations') IS NOT NULL
        OR to_regclass('hr_submission_rules') IS NOT NULL
        OR to_regclass('study_drill_attempts') IS NOT NULL
        OR to_regclass('study_drill_templates') IS NOT NULL THEN
        RAISE EXCEPTION 'Retired HR or Study Drill tables should have been dropped in V17';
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

    -- 7. Verify study plans and tasks remain intact without study drills.
    INSERT INTO study_plans(application_profile_id, title) VALUES (p1, 'Plan') RETURNING id INTO plan_id;
    INSERT INTO study_tasks(plan_id, title) VALUES (plan_id, 'SQL Task') RETURNING id INTO study_task_id;
    IF study_task_id IS NULL THEN
        RAISE EXCEPTION 'Study task insert failed';
    END IF;

    -- 8. Verify relational_payloads round-trip & immutability.
    stored_payload_id := store_interview_payloads(s1, '{"state_version":1,"items":[1,2]}'::jsonb, '{"public":true}'::jsonb);
    IF read_interview_snapshot(s1)::jsonb IS DISTINCT FROM '{"state_version":1,"items":[1,2]}'::jsonb THEN
        RAISE EXCEPTION 'Interview snapshot round-trip failed';
    END IF;
    INSERT INTO admin_audit_log(actor_id, actor_name, action, target_code, summary)
    VALUES (u2, 'Admin Operator', 'MANAGE_INTERVIEW_PRESET', 'coding', 'Updated preset') RETURNING id INTO audit_id;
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

    -- 9. Verify refresh_tokens & password_reset_otps constraints.
    INSERT INTO refresh_tokens(id, user_id, family_id, token_hash, user_token_version, expires_at)
    VALUES (gen_random_uuid(), u1, gen_random_uuid(), repeat('a', 64), 0, clock_timestamp() + interval '1 day');

    INSERT INTO password_reset_otps(id, user_id, otp_hash, expires_at)
    VALUES (gen_random_uuid(), u1, repeat('b', 64), clock_timestamp() + interval '5 minutes');

    BEGIN
        INSERT INTO password_reset_otps(id, user_id, otp_hash, expires_at, attempt_count)
        VALUES (gen_random_uuid(), u1, repeat('c', 64), clock_timestamp() + interval '5 minutes', -1);
        RAISE EXCEPTION 'Negative attempt_count should have been rejected';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    BEGIN
        INSERT INTO password_reset_otps(id, user_id, otp_hash, expires_at, max_attempts)
        VALUES (gen_random_uuid(), u1, repeat('d', 64), clock_timestamp() + interval '5 minutes', 0);
        RAISE EXCEPTION 'Non-positive max_attempts should have been rejected';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
END;
$$;
