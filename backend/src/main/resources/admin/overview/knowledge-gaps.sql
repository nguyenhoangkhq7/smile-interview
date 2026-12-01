WITH profile_skill_rows AS (
    SELECT p.user_id, ps.skill_code AS skill_id,
           nullif(btrim(ps.skill_name), '') AS title,
           ps.semantic_alignment AS alignment
    FROM application_profiles p
    JOIN profile_skills ps ON ps.application_profile_id = p.id
    WHERE p.created_at >= :start AND p.created_at < :end AND p.deleted_at IS NULL
), standalone_analyses AS (
    SELECT s.user_id,
           skill ->> 'jd_skill_id' AS skill_id,
           nullif(btrim(skill ->> 'jd_skill_name'), '') AS title,
           skill ->> 'semantic_alignment' AS alignment
    FROM interview_sessions s
    JOIN session_analyses sa ON sa.session_id = s.id
    CROSS JOIN LATERAL jsonb_array_elements(sa.skill_gap_json) AS skill
    WHERE sa.analyzed_at >= :start AND sa.analyzed_at < :end
), analyses AS (
    SELECT * FROM profile_skill_rows
    UNION ALL
    SELECT * FROM standalone_analyses
), skill_names AS (
    SELECT skill_id, min(title) AS title
    FROM analyses
    WHERE skill_id IS NOT NULL
    GROUP BY skill_id
), interview_evidence AS (
    SELECT s.user_id, a.skill_code AS skill_id, a.assessment
    FROM interview_sessions s
    JOIN interview_objective_assessments a ON a.session_id = s.id
    WHERE s.ended_at >= :start AND s.ended_at < :end
      AND s.status IN ('COMPLETED', 'STOPPED_EARLY', 'CANCELLED')
), candidates AS (
    SELECT user_id FROM analyses WHERE alignment IN ('MATCH', 'PARTIAL', 'MISSING')
    UNION
    SELECT user_id FROM interview_evidence
    WHERE assessment IN ('DEMONSTRATED_ABOVE_TARGET', 'DEMONSTRATED_AT_TARGET',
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
