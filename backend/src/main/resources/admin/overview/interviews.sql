WITH role_counts AS (
    SELECT min(btrim(s.role_title)) AS title,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start) AS current_count,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) < :start) AS previous_count
    FROM interview_sessions s
    WHERE coalesce(s.started_at, s.created_at) >= :previous
      AND coalesce(s.started_at, s.created_at) < :end
      AND nullif(btrim(s.role_title), '') IS NOT NULL
      AND (s.state_version > 0 OR s.status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
    GROUP BY lower(btrim(s.role_title))
    HAVING count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start) > 0
    ORDER BY current_count DESC, title
    LIMIT 5
), finished AS (
    SELECT s.id, s.status, s.termination_reason
    FROM interview_sessions s
    WHERE s.ended_at >= :start AND s.ended_at < :end
      AND s.status IN ('COMPLETED', 'STOPPED_EARLY', 'CANCELLED')
), reasons AS (
    SELECT CASE
               WHEN termination_reason IN ('PLAN_COMPLETE', 'ALL_COMPATIBLE_SKILLS_MASTERED')
                   THEN 'PLAN_COMPLETE'
               WHEN termination_reason IN ('QUESTION_BUDGET', 'TIME_BUDGET', 'USER_STOP')
                   THEN termination_reason
               WHEN termination_reason = 'ADMIN_STOP' THEN 'OTHER'
               WHEN status IN ('STOPPED_EARLY', 'CANCELLED') THEN 'USER_STOP'
               ELSE 'OTHER'
           END AS code
    FROM finished
), assessments AS (
    SELECT a.assessment AS code
    FROM finished f
    JOIN interview_objective_assessments a ON a.session_id = f.id
)
SELECT 'termination' AS category, code, count(*) AS current_count, 0 AS previous_count
FROM reasons GROUP BY code
UNION ALL
SELECT 'assessment', code, count(*), 0 FROM assessments GROUP BY code
UNION ALL
SELECT 'role', title, current_count, previous_count FROM role_counts
