INSERT INTO users(id, username, email, password_hash, role)
VALUES ('a0000000-0000-0000-0000-000000000001', 'Legacy', 'legacy@example.com', 'hash', 'CANDIDATE');

INSERT INTO resumes(id, user_id, file_name, raw_text)
VALUES ('a0000000-0000-0000-0000-000000000002', 'a0000000-0000-0000-0000-000000000001', 'old.pdf', 'CV');

INSERT INTO job_descriptions(id, user_id, title, raw_text)
VALUES ('a0000000-0000-0000-0000-000000000003', 'a0000000-0000-0000-0000-000000000001', 'Backend', 'JD');

INSERT INTO application_profiles(id, user_id, resume_id, jd_id, title, role_title, gap_report_json, blueprint_json)
VALUES (
    'a0000000-0000-0000-0000-000000000004', 'a0000000-0000-0000-0000-000000000001',
    'a0000000-0000-0000-0000-000000000002', 'a0000000-0000-0000-0000-000000000003',
    'Old profile', 'Backend', '{}',
    '{"objectives":[
        {"objective_id":"first","claim":"Diagnose timeouts","required_proficiency":3,"inferred":false,
         "extension_criterion_ids":[],"rubric_version":"old","rubric_fingerprint":"keep-me",
         "criteria":[{"criterion_id":"first:c1","description":"Check logs",
                      "at_target":"Identify cause","expected_evidence":"Identify cause"},
                     {"criterion_id":"first:c2","at_target":"Check retries","expected_evidence":"Review retry logs"}],
         "suitable_modes":[{"mode":"DEBUGGING","criterion_indices":[0],"rationale":"old"},
                           {"mode":"TECHNICAL_EXPLANATION","criterion_indices":[0]}]},
        {"objective_id":"second","suitable_modes":[]},
        {"objective_id":"third","suitable_modes":[{"mode":"DESIGN","rationale":null}]}
    ]}'
), (
    'a0000000-0000-0000-0000-000000000007', 'a0000000-0000-0000-0000-000000000001',
    'a0000000-0000-0000-0000-000000000002', 'a0000000-0000-0000-0000-000000000003',
    'Legacy mode only', 'Backend', '{}',
    '{"objectives":[{"suitable_modes":[{"mode":"DESIGN","rationale":null}]}]}'
);

INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, details_json)
VALUES (
    'a0000000-0000-0000-0000-000000000005', 'a0000000-0000-0000-0000-000000000004', 'payments', 'Payments',
    '{"job_tasks":[{"task_id":"first","description":"Old paraphrase","evidence_spans":["Troubleshoot timeouts"]},
                   {"task_id":"second","description":null,"evidence_spans":["Fix retries"]}],
      "matched_cv_skill_id":"http"}'
);

INSERT INTO profile_objectives(id, application_profile_id, skill_code, objective_code, claim, target_depth)
VALUES (
    'a0000000-0000-0000-0000-000000000008', 'a0000000-0000-0000-0000-000000000004',
    'payments', 'first', 'Diagnose timeouts', 3
);

INSERT INTO profile_criteria(id, profile_objective_id, criterion_code, description, at_target_anchor)
VALUES (
    'a0000000-0000-0000-0000-000000000009', 'a0000000-0000-0000-0000-000000000008',
    'first:c1', 'Check logs', 'Identify cause'
);

INSERT INTO interview_sessions(id, user_id, application_profile_id, attempt_number, snapshot_json)
VALUES (
    'a0000000-0000-0000-0000-000000000006', 'a0000000-0000-0000-0000-000000000001',
    'a0000000-0000-0000-0000-000000000004', 1, '{"queue":["first"]}'
);
