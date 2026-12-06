WITH daily_events AS (
    SELECT (created_at AT TIME ZONE :zone)::date AS event_day,
           count(*) AS analyses, 0 AS completed
    FROM skill_gap_jobs
    WHERE status = 'SUCCEEDED' AND created_at >= :start AND created_at < :end
    GROUP BY 1
    UNION ALL
    SELECT (p.analysis_analyzed_at AT TIME ZONE :zone)::date AS event_day,
           count(*), 0
    FROM application_profiles p
    WHERE p.analysis_analyzed_at >= :start AND p.analysis_analyzed_at < :end
      AND p.deleted_at IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM skill_gap_jobs j
          WHERE j.application_profile_id = p.id AND j.status = 'SUCCEEDED'
      )
    GROUP BY 1
    UNION ALL
    SELECT (ended_at AT TIME ZONE :zone)::date AS event_day,
           0 AS analyses, count(*) AS completed
    FROM interview_sessions
    WHERE status = 'COMPLETED' AND ended_at >= :start AND ended_at < :end
    GROUP BY 1
)
SELECT event_day, sum(analyses) AS analyses, sum(completed) AS completed
FROM daily_events
GROUP BY event_day
ORDER BY event_day
