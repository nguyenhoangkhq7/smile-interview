WITH profile_skill_rows AS (
    SELECT application_profile_owner(p.id) AS user_id, ps.skill_code AS skill_id,
           nullif(btrim(ps.skill_name), '') AS title,
           ps.semantic_alignment AS alignment
    FROM application_profiles p
    JOIN profile_skills ps ON ps.application_profile_id = p.id
    WHERE ps.skill_code <> 'jd-source-duties'
      AND coalesce(p.analysis_analyzed_at, p.created_at) >= :start
      AND coalesce(p.analysis_analyzed_at, p.created_at) < :end AND p.deleted_at IS NULL
), analyses AS (
    SELECT * FROM profile_skill_rows
), skill_names AS (
    SELECT skill_id, min(title) AS title
    FROM analyses
    WHERE skill_id IS NOT NULL
    GROUP BY skill_id
), interview_evidence AS (
    SELECT coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id)) AS user_id,
           a.skill_code AS skill_id, a.assessment
    FROM interview_sessions s
    JOIN interview_objective_assessments a ON a.session_id = s.id
    WHERE a.skill_code <> 'jd-source-duties'
      AND s.ended_at >= :start AND s.ended_at < :end
      AND s.status IN ('COMPLETED', 'STOPPED_EARLY', 'CANCELLED')
), candidates AS (
    SELECT user_id FROM analyses WHERE user_id IS NOT NULL AND alignment IN ('MATCH', 'PARTIAL', 'MISSING')
    UNION
    SELECT user_id FROM interview_evidence
    WHERE user_id IS NOT NULL
      AND assessment IN ('DEMONSTRATED_ABOVE_TARGET', 'DEMONSTRATED_AT_TARGET',
                         'DEMONSTRATED_BELOW_TARGET', 'NOT_DEMONSTRATED', 'INSUFFICIENT_EVIDENCE')
), gaps AS (
    SELECT user_id, coalesce(nullif(btrim(skill_id), ''), lower(title)) AS skill_key, title
    FROM analyses WHERE alignment IN ('PARTIAL', 'MISSING')
    UNION ALL
    SELECT e.user_id, nullif(btrim(e.skill_id), ''), n.title
    FROM interview_evidence e
    LEFT JOIN skill_names n ON n.skill_id = e.skill_id
    WHERE e.assessment IN ('DEMONSTRATED_BELOW_TARGET', 'NOT_DEMONSTRATED')
), ranked AS (
    SELECT coalesce(min(title), replace(skill_key, '_', ' ')) AS title,
           count(DISTINCT user_id) AS candidate_count
    FROM gaps
    WHERE skill_key IS NOT NULL
    GROUP BY skill_key
    ORDER BY candidate_count DESC, title, skill_key
    LIMIT 5
)
SELECT title, candidate_count, (SELECT count(*) FROM candidates) AS total_candidates
FROM ranked
ORDER BY candidate_count DESC, title
