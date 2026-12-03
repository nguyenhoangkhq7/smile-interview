-- PostgreSQL. Chạy lần lượt hai truy vấn SELECT.
-- 1. Thay email bên dưới, đối chiếu tên tài liệu và thời điểm để lấy profile_id.
SELECT p.id AS profile_id,
       p.status AS profile_status,
       r.file_name AS cv_filename,
       d.title AS jd_title,
       p.created_at AS profile_created_at,
       p.analysis_analyzed_at AS analyzed_at,
       j.id AS latest_job_id,
       j.status AS latest_job_status
FROM application_profiles p
JOIN resumes r ON r.id = p.resume_id
JOIN job_descriptions d ON d.id = p.jd_id
JOIN users u ON u.id = r.user_id
LEFT JOIN LATERAL (
    SELECT id, status
    FROM skill_gap_jobs
    WHERE application_profile_id = p.id
    ORDER BY created_at DESC, id DESC
    LIMIT 1
) j ON true
WHERE lower(u.email) = lower('email@example.com')
  AND p.deleted_at IS NULL
ORDER BY p.created_at DESC, p.id DESC;

-- 2. Dán profile_id vào đây. Kết quả có một dòng JSON cho mỗi nhóm dữ liệu.
-- Mỗi job lưu trạng thái và bước được ghi gần nhất. Phân tích lại thay thế kết quả hiện tại của hồ sơ.
WITH profile AS (
    SELECT *
    FROM application_profiles
    WHERE id = '00000000-0000-0000-0000-000000000000'::uuid
),
jobs AS (
    SELECT j.*, nullif(coalesce(j.phase_override, skill_gap_step_phase(j.step)), 'UNSPECIFIED') AS phase,
           j.claimed_at - j.created_at AS time_to_last_claim,
           j.finished_at - j.claimed_at AS time_from_last_claim_to_finish
    FROM skill_gap_jobs j JOIN profile p ON p.id = j.application_profile_id
),
cv_skills AS (
    SELECT c.*
    FROM profile_cv_skills c JOIN profile p ON p.id = c.application_profile_id
),
eligibility AS (
    SELECT c.*
    FROM profile_eligibility_conditions c JOIN profile p ON p.id = c.application_profile_id
),
jd_skills AS (
    SELECT s.*, c.skill_code AS matched_cv_skill_code
    FROM profile_skills s JOIN profile p ON p.id = s.application_profile_id
    LEFT JOIN cv_skills c ON c.id = s.matched_cv_skill_id
),
tasks AS (
    SELECT t.*, s.skill_code
    FROM profile_skill_tasks t JOIN jd_skills s ON s.id = t.profile_skill_id
),
analysis_evidence AS (
    SELECT e.*, c.skill_code AS owner_code
    FROM profile_evidence_texts e JOIN cv_skills c ON c.id = e.cv_skill_id
    UNION ALL
    SELECT e.*, s.skill_code
    FROM profile_evidence_texts e JOIN jd_skills s ON s.id = e.profile_skill_id
    UNION ALL
    SELECT e.*, c.condition_code
    FROM profile_evidence_texts e JOIN eligibility c ON c.id = e.eligibility_condition_id
    UNION ALL
    SELECT e.*, t.task_code
    FROM profile_evidence_texts e JOIN tasks t ON t.id = e.skill_task_id
)
SELECT section, data
FROM profile p
JOIN resumes r ON r.id = p.resume_id
JOIN job_descriptions d ON d.id = p.jd_id
CROSS JOIN LATERAL (VALUES
    (1, 'profile', jsonb_build_object(
        'profile_id', p.id, 'owner_id', r.user_id, 'status', p.status,
        'title', p.title, 'company', p.company, 'role_title', p.role_title,
        'created_at', p.created_at, 'deleted_at', p.deleted_at
    )),
    (2, 'cv_input', to_jsonb(r)),
    (3, 'jd_input', to_jsonb(d)),
    (4, 'analysis_jobs', coalesce((
        SELECT jsonb_agg(to_jsonb(j) - 'claim_token' ORDER BY j.created_at, j.id)
        FROM jobs j
    ), '[]'::jsonb)),
    (5, 'current_analysis_report', CASE WHEN p.analysis_analyzed_at IS NOT NULL THEN jsonb_build_object(
        'analyzed_at', p.analysis_analyzed_at,
        'input_key', p.analysis_input_key,
        'runtime_revision', p.analysis_runtime_revision,
        'matching_score', p.analysis_matching_score,
        'degraded', p.analysis_degraded,
        'scoring_method', p.analysis_scoring_method,
        'scoring_weight_total', p.analysis_scoring_weight_total,
        'scoring_weighted_coverage', p.analysis_scoring_weighted_coverage,
        'eligibility_state', p.analysis_eligibility_state
    ) END),
    (6, 'cv_skills', coalesce((
        SELECT jsonb_agg(to_jsonb(c) ORDER BY c.sort_order, c.id)
        FROM cv_skills c
    ), '[]'::jsonb)),
    (7, 'eligibility_conditions', coalesce((
        SELECT jsonb_agg(to_jsonb(c) ORDER BY c.sort_order, c.id)
        FROM eligibility c
    ), '[]'::jsonb)),
    (8, 'jd_skills_and_gaps', coalesce((
        SELECT jsonb_agg(
            to_jsonb(s) - ARRAY['hr_finding', 'hr_reviewed_by', 'hr_reviewed_at']
            ORDER BY s.sort_order, s.id
        )
        FROM jd_skills s
    ), '[]'::jsonb)),
    (9, 'jd_skill_tasks', coalesce((
        SELECT jsonb_agg(to_jsonb(t) ORDER BY t.skill_code, t.sort_order, t.id)
        FROM tasks t
    ), '[]'::jsonb)),
    (10, 'analysis_evidence_texts', coalesce((
        SELECT jsonb_agg(to_jsonb(e) ORDER BY e.kind, e.owner_code, e.sort_order, e.id)
        FROM analysis_evidence e
    ), '[]'::jsonb)),
    (11, 'analysis_push_deliveries', coalesce((
        SELECT jsonb_agg(to_jsonb(n) ORDER BY j.created_at, j.id, n.subscription_id)
        FROM analysis_push_deliveries n JOIN jobs j ON j.id = n.job_id
    ), '[]'::jsonb)),
    -- Sau khi kích hoạt hồ sơ, hệ thống có thể tạo blueprint và mở lượt phỏng vấn.
    (12, 'interview_blueprint', read_profile_blueprint(p.id)),
    (13, 'interview_attempts', coalesce((
        SELECT jsonb_agg(
            jsonb_build_object('id', s.id, 'attempt_number', s.attempt_number, 'status', s.status,
                               'created_at', s.created_at, 'started_at', s.started_at, 'ended_at', s.ended_at)
            ORDER BY s.attempt_number, s.id
        )
        FROM interview_sessions s WHERE s.application_profile_id = p.id
    ), '[]'::jsonb))
) AS sections(position, section, data)
ORDER BY position;
