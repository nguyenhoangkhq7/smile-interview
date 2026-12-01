-- Verify normalized 3NF schema constraints, composite ownership FKs, exclusivity rules, and cascade behavior.

DO $$
DECLARE
    u1 UUID := '10000000-0000-0000-0000-000000000001';
    u2 UUID := '10000000-0000-0000-0000-000000000002';
    r1 UUID := '20000000-0000-0000-0000-000000000001';
    r2 UUID := '20000000-0000-0000-0000-000000000002';
    r_other UUID := '20000000-0000-0000-0000-000000000099';
    jd1 UUID := '30000000-0000-0000-0000-000000000001';
    p1 UUID := '40000000-0000-0000-0000-000000000001';
    sk1 UUID := '50000000-0000-0000-0000-000000000001';
    obj1 UUID := '60000000-0000-0000-0000-000000000001';
    crit1 UUID := '70000000-0000-0000-0000-000000000001';
    s_standalone UUID := '80000000-0000-0000-0000-000000000001';
    s_attempt1 UUID := '80000000-0000-0000-0000-000000000002';
    turn1 UUID := '90000000-0000-0000-0000-000000000001';
    ev1 UUID := '91000000-0000-0000-0000-000000000001';
    cmd1 UUID := '92000000-0000-0000-0000-000000000001';
    req1 UUID := '93000000-0000-0000-0000-000000000001';
    plan_id BIGINT;
    task_id BIGINT;
    core_flag BOOLEAN;
BEGIN
    INSERT INTO users(id, username, email, password_hash, role)
    VALUES
        (u1, 'Candidate One', 'u1@example.com', 'hash', 'CANDIDATE'),
        (u2, 'Candidate Two', 'u2@example.com', 'hash', 'CANDIDATE');

    -- 1. Single default resume per user (replaces circular users.default_resume_id FK).
    INSERT INTO resumes(id, user_id, file_name, raw_text, is_default)
    VALUES (r1, u1, 'cv1.pdf', 'Java Spring PostgreSQL', TRUE);
    BEGIN
        INSERT INTO resumes(id, user_id, file_name, raw_text, is_default)
        VALUES (r2, u1, 'cv2.pdf', 'Python FastAPI', TRUE);
        RAISE EXCEPTION 'duplicate default resume accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO resumes(id, user_id, file_name, raw_text, is_default)
    VALUES (r2, u1, 'cv2.pdf', 'Python FastAPI', FALSE),
           (r_other, u2, 'other.pdf', 'Other CV', TRUE);

    INSERT INTO job_descriptions(id, user_id, title, raw_text)
    VALUES (jd1, u1, 'Backend Engineer', 'Build APIs in Java and PostgreSQL');

    -- 2. Cross-user resume attachment on application_profiles must be blocked by composite FK.
    BEGIN
        INSERT INTO application_profiles(id, user_id, resume_id, jd_id, title, role_title, gap_report_json)
        VALUES (p1, u1, r_other, jd1, 'Bad Profile', 'Backend', '{}'::jsonb);
        RAISE EXCEPTION 'cross-user resume accepted on application_profiles';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    INSERT INTO application_profiles(id, user_id, resume_id, jd_id, title, role_title, matching_score, gap_report_json)
    VALUES (p1, u1, r1, jd1, 'Backend Profile', 'Backend Engineer', 0.8250, '{"matching_score":0.825}'::jsonb);

    -- 3. Deleting a resume still referenced by an application_profile must be blocked.
    BEGIN
        DELETE FROM resumes WHERE id = r1;
        RAISE EXCEPTION 'referenced resume deleted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 4. Normalized skills + generated is_core + objectives + criteria.
    INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, semantic_alignment, importance_weight)
    VALUES (sk1, p1, 'postgresql', 'PostgreSQL', 'PARTIAL', 0.8500)
    RETURNING is_core INTO core_flag;
    IF core_flag IS NOT TRUE THEN
        RAISE EXCEPTION 'is_core generated column failed';
    END IF;

    INSERT INTO profile_objectives(id, application_profile_id, skill_code, objective_code, claim, target_depth)
    VALUES (obj1, p1, 'postgresql', 'obj_pg_index', 'Design composite indexes', 3);

    INSERT INTO profile_criteria(id, profile_objective_id, criterion_code, description, is_essential)
    VALUES (crit1, obj1, 'crit_pg_plan', 'Explain index scan plan', TRUE);

    -- 5. Profile-session exclusivity: profile attempt must not duplicate resume_id or jd_id.
    BEGIN
        INSERT INTO interview_sessions(id, user_id, application_profile_id, attempt_number, resume_id, jd_id, status)
        VALUES (s_attempt1, u1, p1, 1, r1, jd1, 'NOT_STARTED');
        RAISE EXCEPTION 'profile attempt with duplicated resume_id/jd_id accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    INSERT INTO interview_sessions(id, user_id, resume_id, jd_id, status)
    VALUES (s_standalone, u1, r1, jd1, 'NOT_STARTED');

    INSERT INTO session_analyses(session_id, input_key, skill_gap_json, gap_report_json)
    VALUES (s_standalone, 'abc123', '[]'::jsonb, '{}'::jsonb);

    INSERT INTO interview_sessions(id, user_id, application_profile_id, attempt_number, status, interaction_mode, state_version, config_json, snapshot_json, public_json)
    VALUES (s_attempt1, u1, p1, 1, 'IN_PROGRESS', 'TEXT', 1, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb);

    -- 6. Turns, assessments, evidences, idempotency commands.
    INSERT INTO interview_turns(id, session_id, external_turn_id, turn_index, profile_objective_id, objective_code, question_mode, question_depth, question_text)
    VALUES (turn1, s_attempt1, 'turn-1', 1, obj1, 'obj_pg_index', 'TECHNICAL_EXPLANATION', 3, 'How does a B-Tree composite index work?');

    BEGIN
        INSERT INTO interview_turns(id, session_id, external_turn_id, turn_index, question_text)
        VALUES ('90000000-0000-0000-0000-000000000002', s_attempt1, 'turn-1', 2, 'Duplicate turn');
        RAISE EXCEPTION 'duplicate external_turn_id accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    INSERT INTO interview_objective_assessments(id, session_id, profile_objective_id, skill_code, objective_code, assessment)
    VALUES ('94000000-0000-0000-0000-000000000001', s_attempt1, obj1, 'postgresql', 'obj_pg_index', 'DEMONSTRATED_BELOW_TARGET');

    INSERT INTO interview_evidences(id, turn_id, profile_criterion_id, criterion_code, observation, performance, response_excerpt)
    VALUES (ev1, turn1, crit1, 'crit_pg_plan', 'SUPPORTS', 'BELOW', 'I only know basic select');

    INSERT INTO interview_commands(id, session_id, request_id, request_hash, response_json)
    VALUES (cmd1, s_attempt1, req1, 'hash1', '{}'::jsonb);

    BEGIN
        INSERT INTO interview_commands(id, session_id, request_id, request_hash, response_json)
        VALUES ('92000000-0000-0000-0000-000000000002', s_attempt1, req1, 'hash1', '{}'::jsonb);
        RAISE EXCEPTION 'duplicate idempotency request accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    -- 7. Study plan + strict 3NF FKs to profile_skills, profile_objectives, profile_criteria, interview_sessions.
    INSERT INTO study_plans(application_profile_id, source_session_id, title)
    VALUES (p1, s_attempt1, 'Backend Prep')
    RETURNING id INTO plan_id;

    INSERT INTO study_tasks(plan_id, skill_code, source_profile_skill_id, source_profile_objective_id, source_session_id, title)
    VALUES (plan_id, 'postgresql', sk1, obj1, s_attempt1, 'Review PostgreSQL Indexing')
    RETURNING id INTO task_id;

    INSERT INTO study_task_checklist_items(task_id, source_profile_criterion_id, source_session_id, content)
    VALUES (task_id, crit1, s_attempt1, 'Practice EXPLAIN ANALYZE');

    -- 8. Skill gap job composite FK ensures owner_id matches session owner.
    INSERT INTO skill_gap_jobs(id, session_id, owner_id, input_key, status)
    VALUES ('95000000-0000-0000-0000-000000000001', s_standalone, u1, 'abc123', 'PENDING');

    BEGIN
        INSERT INTO skill_gap_jobs(id, session_id, owner_id, input_key, status)
        VALUES ('95000000-0000-0000-0000-000000000002', s_standalone, u2, 'abc123', 'PENDING');
        RAISE EXCEPTION 'cross-user skill_gap_job accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 9. Audit log preserves record when actor user is deleted (ON DELETE SET NULL).
    INSERT INTO admin_audit_log(actor_id, actor_name, action, target_type, target_code, summary)
    VALUES (u2, 'Candidate Two', 'USER_LOCK', 'USER', u1::text, 'Test audit');

    DELETE FROM users WHERE id = u2;
    IF NOT EXISTS (SELECT 1 FROM admin_audit_log WHERE actor_id IS NULL AND actor_name = 'Candidate Two') THEN
        RAISE EXCEPTION 'audit log did not preserve record with NULL actor_id on user delete';
    END IF;

    -- 10. Deleting a user cascades cleanly through profiles, sessions, resumes, JDs, study plans, jobs.
    DELETE FROM users WHERE id = u1;
    IF EXISTS (SELECT 1 FROM application_profiles WHERE id = p1)
        OR EXISTS (SELECT 1 FROM interview_sessions WHERE id IN (s_standalone, s_attempt1))
        OR EXISTS (SELECT 1 FROM interview_turns WHERE id = turn1)
        OR EXISTS (SELECT 1 FROM interview_evidences WHERE id = ev1)
        OR EXISTS (SELECT 1 FROM interview_commands WHERE id = cmd1)
        OR EXISTS (SELECT 1 FROM study_plans WHERE id = plan_id)
        OR EXISTS (SELECT 1 FROM resumes WHERE id IN (r1, r2))
        OR EXISTS (SELECT 1 FROM job_descriptions WHERE id = jd1) THEN
        RAISE EXCEPTION 'cascade deletion from users failed';
    END IF;
END $$;
