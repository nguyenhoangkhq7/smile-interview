WITH users_by_period AS (
    SELECT count(*) FILTER (WHERE created_at >= :start) AS current_count,
           count(*) FILTER (WHERE created_at < :start) AS previous_count
    FROM users
    WHERE created_at >= :previous AND created_at < :end
), profiles_by_period AS (
    SELECT count(*) FILTER (WHERE activated_at >= :start) AS current_count,
           count(*) FILTER (WHERE activated_at < :start) AS previous_count
    FROM application_profiles
    WHERE activated_at >= :previous AND activated_at < :end AND deleted_at IS NULL AND status = 'ACTIVE'
), interviews_by_period AS (
    SELECT count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start) AS current_count,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) < :start) AS previous_count,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start AND s.status = 'COMPLETED') AS completed_count,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) < :start AND s.status = 'COMPLETED') AS previous_completed,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start
               AND coalesce(s.interaction_mode, c.interaction_mode) = 'TEXT') AS text_count,
           count(*) FILTER (WHERE coalesce(s.started_at, s.created_at) >= :start
               AND coalesce(s.interaction_mode, c.interaction_mode) = 'VOICE') AS voice_count
    FROM interview_sessions s
    LEFT JOIN interview_configurations c ON c.session_id = s.id
    WHERE coalesce(s.started_at, s.created_at) >= :previous
      AND coalesce(s.started_at, s.created_at) < :end
      AND (s.state_version > 0 OR s.status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
), job_counts AS (
    SELECT count(*) AS total,
           count(*) FILTER (WHERE status = 'SUCCEEDED') AS successful
    FROM skill_gap_jobs
    WHERE created_at >= :start AND created_at < :end
)
SELECT u.current_count AS users, u.previous_count AS previous_users,
       p.current_count AS profiles, p.previous_count AS previous_profiles,
       i.current_count AS interviews, i.previous_count AS previous_interviews,
       i.completed_count, i.previous_completed, i.text_count, i.voice_count,
       j.total AS jobs, j.successful AS successful_jobs
FROM users_by_period u, profiles_by_period p, interviews_by_period i, job_counts j
