package fit.iuh.modules.admin.reports.repository;

import fit.iuh.modules.admin.overview.model.OverviewRange.Window;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

import java.time.ZoneId;
import java.util.List;

@Repository
@RequiredArgsConstructor
public class AdminReportsRepository {
    private final NamedParameterJdbcTemplate jdbc;

    public FunnelCounts funnel(Window window, ZoneId zone) {
        String sql = """
                WITH eligible_users AS (
                    SELECT id FROM users
                    WHERE role IN ('USER', 'CANDIDATE')
                      AND created_at >= :start AND created_at < :end
                ), active_profiles AS (
                    SELECT DISTINCT application_profile_owner(p.id) AS user_id
                    FROM application_profiles p
                    WHERE p.deleted_at IS NULL AND p.created_at >= :start AND p.created_at < :end
                ), interviewed AS (
                    SELECT DISTINCT coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id)) AS user_id
                    FROM interview_sessions s
                    WHERE coalesce(s.started_at, s.created_at) >= :start
                      AND coalesce(s.started_at, s.created_at) < :end
                      AND (s.state_version > 0 OR s.status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
                ), with_plan AS (
                    SELECT DISTINCT application_profile_owner(p.application_profile_id) AS user_id
                    FROM study_plans p
                    JOIN application_profiles a ON a.id = p.application_profile_id
                    WHERE a.deleted_at IS NULL AND p.created_at >= :start AND p.created_at < :end
                ), practiced AS (
                    SELECT DISTINCT application_profile_owner(p.application_profile_id) AS user_id
                    FROM study_tasks t
                    JOIN study_plans p ON p.id = t.plan_id
                    JOIN application_profiles a ON a.id = p.application_profile_id
                    WHERE a.deleted_at IS NULL AND t.status = 'DONE'
                      AND coalesce(t.completed_at, t.updated_at) >= :start
                      AND coalesce(t.completed_at, t.updated_at) < :end
                    UNION
                    SELECT DISTINCT application_profile_owner(p.application_profile_id) AS user_id
                    FROM study_drill_attempts d
                    JOIN study_tasks t ON t.id = d.task_id
                    JOIN study_plans p ON p.id = t.plan_id
                    JOIN application_profiles a ON a.id = p.application_profile_id
                    WHERE a.deleted_at IS NULL AND d.submitted_at IS NOT NULL
                      AND d.submitted_at >= :start AND d.submitted_at < :end
                ), reinterviewed AS (
                    SELECT user_id
                    FROM (
                        SELECT coalesce(s.standalone_user_id, application_profile_owner(s.application_profile_id)) AS user_id,
                               count(*) AS cnt,
                               max(coalesce(s.attempt_number, 1)) AS max_attempt
                        FROM interview_sessions s
                        WHERE coalesce(s.started_at, s.created_at) >= :start
                          AND coalesce(s.started_at, s.created_at) < :end
                          AND (s.state_version > 0 OR s.status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
                        GROUP BY 1
                    ) grouped
                    WHERE user_id IS NOT NULL AND (cnt >= 2 OR max_attempt >= 2)
                )
                SELECT (SELECT count(*) FROM eligible_users) AS registered,
                       (SELECT count(*) FROM active_profiles WHERE user_id IS NOT NULL) AS profiled,
                       (SELECT count(*) FROM interviewed WHERE user_id IS NOT NULL) AS interviewed,
                       (SELECT count(*) FROM with_plan WHERE user_id IS NOT NULL) AS planned,
                       (SELECT count(*) FROM practiced WHERE user_id IS NOT NULL) AS practiced,
                       (SELECT count(*) FROM reinterviewed) AS reinterviewed
                """;
        return jdbc.queryForObject(sql, params(window, zone), (rs, row) -> new FunnelCounts(
                rs.getLong("registered"),
                rs.getLong("profiled"),
                rs.getLong("interviewed"),
                rs.getLong("planned"),
                rs.getLong("practiced"),
                rs.getLong("reinterviewed")
        ));
    }

    public ReadinessRow readiness(Window window, ZoneId zone) {
        String sql = """
                WITH scored AS (
                    SELECT id, application_profile_id, attempt_number, weighted_readiness_percent AS score
                    FROM interview_sessions
                    WHERE weighted_readiness_percent IS NOT NULL
                      AND coalesce(ended_at, started_at, created_at) >= :start
                      AND coalesce(ended_at, started_at, created_at) < :end
                ), profile_progression AS (
                    SELECT application_profile_id,
                           (array_agg(weighted_readiness_percent ORDER BY attempt_number ASC, id ASC))[1] AS first_score,
                           (array_agg(weighted_readiness_percent ORDER BY attempt_number DESC, id DESC))[1] AS latest_score,
                           count(*) AS attempts
                    FROM interview_sessions
                    WHERE application_profile_id IS NOT NULL
                      AND weighted_readiness_percent IS NOT NULL
                      AND coalesce(ended_at, started_at, created_at) < :end
                    GROUP BY application_profile_id
                    HAVING count(*) >= 2
                       AND max(coalesce(ended_at, started_at, created_at)) >= :start
                )
                SELECT (SELECT avg(score)::double precision FROM scored) AS avg_readiness,
                       (SELECT count(*) FROM scored) AS scored_sessions,
                       (SELECT count(*) FILTER (WHERE score < 40) FROM scored) AS bucket_low,
                       (SELECT count(*) FILTER (WHERE score >= 40 AND score < 60) FROM scored) AS bucket_mid,
                       (SELECT count(*) FILTER (WHERE score >= 60 AND score < 80) FROM scored) AS bucket_good,
                       (SELECT count(*) FILTER (WHERE score >= 80) FROM scored) AS bucket_high,
                       (SELECT count(*) FROM profile_progression) AS retake_profiles,
                       (SELECT avg(first_score)::double precision FROM profile_progression) AS first_avg,
                       (SELECT avg(latest_score)::double precision FROM profile_progression) AS latest_avg,
                       (SELECT avg(latest_score - first_score)::double precision FROM profile_progression) AS avg_delta,
                       (SELECT count(*) FILTER (WHERE latest_score > first_score) FROM profile_progression) AS improved_profiles
                """;
        return jdbc.queryForObject(sql, params(window, zone), (rs, row) -> new ReadinessRow(
                rs.getObject("avg_readiness", Double.class),
                rs.getLong("scored_sessions"),
                rs.getLong("bucket_low"),
                rs.getLong("bucket_mid"),
                rs.getLong("bucket_good"),
                rs.getLong("bucket_high"),
                rs.getLong("retake_profiles"),
                rs.getObject("first_avg", Double.class),
                rs.getObject("latest_avg", Double.class),
                rs.getObject("avg_delta", Double.class),
                rs.getLong("improved_profiles")
        ));
    }

    public DrillSummaryRow drillSummary(Window window, ZoneId zone) {
        String sql = """
                WITH attempt_stats AS (
                    SELECT d.id, d.submitted_at, d.score,
                           (SELECT count(*) FROM study_drill_questions q WHERE q.attempt_id = d.id) AS q_count
                    FROM study_drill_attempts d
                    WHERE d.created_at >= :start AND d.created_at < :end
                      AND d.review <> 'REJECTED'
                ), task_stats AS (
                    SELECT count(*) AS total_tasks,
                           count(*) FILTER (WHERE t.status = 'DONE') AS done_tasks
                    FROM study_tasks t
                    JOIN study_plans p ON p.id = t.plan_id
                    JOIN application_profiles a ON a.id = p.application_profile_id
                    WHERE a.deleted_at IS NULL
                      AND t.created_at >= :start AND t.created_at < :end
                )
                SELECT (SELECT count(*) FROM attempt_stats) AS total_attempts,
                       (SELECT count(*) FILTER (WHERE submitted_at IS NOT NULL) FROM attempt_stats) AS submitted_attempts,
                       (SELECT count(*) FILTER (WHERE score IS NOT NULL AND q_count > 0) FROM attempt_stats) AS graded_attempts,
                       (SELECT coalesce(sum(score) FILTER (WHERE score IS NOT NULL AND q_count > 0), 0) FROM attempt_stats) AS total_correct,
                       (SELECT coalesce(sum(q_count) FILTER (WHERE score IS NOT NULL AND q_count > 0), 0) FROM attempt_stats) AS total_questions,
                       (SELECT count(*) FROM study_drill_templates WHERE published) AS published_questions,
                       (SELECT total_tasks FROM task_stats) AS total_tasks,
                       (SELECT done_tasks FROM task_stats) AS done_tasks
                """;
        return jdbc.queryForObject(sql, params(window, zone), (rs, row) -> new DrillSummaryRow(
                rs.getLong("total_attempts"),
                rs.getLong("submitted_attempts"),
                rs.getLong("graded_attempts"),
                rs.getLong("total_correct"),
                rs.getLong("total_questions"),
                rs.getLong("published_questions"),
                rs.getLong("total_tasks"),
                rs.getLong("done_tasks")
        ));
    }

    public List<SkillDrillRow> topDrillSkills(Window window, ZoneId zone) {
        String sql = """
                WITH attempt_stats AS (
                    SELECT lower(btrim(d.skill)) AS skill_key,
                           min(btrim(d.skill)) OVER (PARTITION BY lower(btrim(d.skill))) AS skill_label,
                           d.submitted_at, d.score,
                           (SELECT count(*) FROM study_drill_questions q WHERE q.attempt_id = d.id) AS q_count
                    FROM study_drill_attempts d
                    WHERE d.created_at >= :start AND d.created_at < :end
                      AND d.review <> 'REJECTED'
                )
                SELECT skill_label AS skill,
                       count(*) AS attempts,
                       count(*) FILTER (WHERE submitted_at IS NOT NULL) AS submitted,
                       coalesce(sum(score) FILTER (WHERE score IS NOT NULL AND q_count > 0), 0) AS total_correct,
                       coalesce(sum(q_count) FILTER (WHERE score IS NOT NULL AND q_count > 0), 0) AS total_questions
                FROM attempt_stats
                WHERE skill_key <> ''
                GROUP BY skill_key, skill_label
                ORDER BY attempts DESC, skill_label ASC
                LIMIT 6
                """;
        return jdbc.query(sql, params(window, zone), (rs, row) -> new SkillDrillRow(
                rs.getString("skill"),
                rs.getLong("attempts"),
                rs.getLong("submitted"),
                rs.getLong("total_correct"),
                rs.getLong("total_questions")
        ));
    }

    public Double averageInterviewDuration(Window window, ZoneId zone) {
        String sql = """
                SELECT avg(EXTRACT(EPOCH FROM (ended_at - started_at)))
                           FILTER (WHERE started_at IS NOT NULL AND ended_at IS NOT NULL
                                     AND ended_at > started_at
                                     AND EXTRACT(EPOCH FROM (ended_at - started_at)) <= 7200)::double precision
                FROM interview_sessions
                WHERE coalesce(started_at, created_at) >= :start
                  AND coalesce(started_at, created_at) < :end
                  AND (state_version > 0 OR status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
                """;
        return jdbc.queryForObject(sql, params(window, zone), Double.class);
    }

    public List<HrStageRow> hrStageScores(Window window, ZoneId zone) {
        String sql = """
                SELECT e.stage,
                       count(*) AS cnt,
                       avg(e.score)::double precision AS avg_score
                FROM hr_stage_evaluations e
                JOIN application_profiles p ON p.id = e.application_profile_id
                WHERE p.deleted_at IS NULL
                  AND e.reviewed_at >= :start
                  AND e.reviewed_at < :end
                GROUP BY e.stage
                """;
        return jdbc.query(sql, params(window, zone), (rs, row) -> new HrStageRow(
                rs.getString("stage"),
                rs.getLong("cnt"),
                rs.getObject("avg_score", Double.class)
        ));
    }

    public HrEvalSummaryRow hrEvalSummary(Window window, ZoneId zone) {
        String sql = """
                SELECT count(*) AS total_evals,
                       avg(e.score)::double precision AS avg_score
                FROM hr_stage_evaluations e
                JOIN application_profiles p ON p.id = e.application_profile_id
                WHERE p.deleted_at IS NULL
                  AND e.reviewed_at >= :start
                  AND e.reviewed_at < :end
                """;
        return jdbc.queryForObject(sql, params(window, zone), (rs, row) -> new HrEvalSummaryRow(
                rs.getLong("total_evals"),
                rs.getObject("avg_score", Double.class)
        ));
    }

    public List<ModeRow> modeComparison(Window window, ZoneId zone) {
        String sql = """
                SELECT interaction_mode AS mode,
                       count(*) AS sessions,
                       count(*) FILTER (WHERE status = 'COMPLETED') AS completed,
                       avg(weighted_readiness_percent)::double precision AS avg_readiness,
                       avg(EXTRACT(EPOCH FROM (ended_at - started_at)))
                           FILTER (WHERE started_at IS NOT NULL AND ended_at IS NOT NULL
                                     AND ended_at > started_at
                                     AND EXTRACT(EPOCH FROM (ended_at - started_at)) <= 7200)::double precision AS avg_duration
                FROM interview_sessions
                WHERE interaction_mode IN ('TEXT', 'VOICE')
                  AND coalesce(started_at, created_at) >= :start
                  AND coalesce(started_at, created_at) < :end
                  AND (state_version > 0 OR status IN ('IN_PROGRESS', 'COMPLETED', 'STOPPED_EARLY', 'CANCELLED'))
                GROUP BY interaction_mode
                ORDER BY interaction_mode ASC
                """;
        return jdbc.query(sql, params(window, zone), (rs, row) -> new ModeRow(
                rs.getString("mode"),
                rs.getLong("sessions"),
                rs.getLong("completed"),
                rs.getObject("avg_readiness", Double.class),
                rs.getObject("avg_duration", Double.class)
        ));
    }

    public AiSlaRow aiSla(Window window, ZoneId zone) {
        String sql = """
                SELECT count(*) AS total_jobs,
                       count(*) FILTER (WHERE status = 'SUCCEEDED') AS succeeded_jobs,
                       count(*) FILTER (WHERE status = 'FAILED') AS failed_jobs,
                       count(*) FILTER (WHERE degraded IS TRUE) AS degraded_jobs,
                       avg(EXTRACT(EPOCH FROM (finished_at - claimed_at)))
                           FILTER (WHERE claimed_at IS NOT NULL AND finished_at IS NOT NULL
                                     AND finished_at >= claimed_at)::double precision AS avg_sec,
                       percentile_cont(0.95) WITHIN GROUP (
                           ORDER BY EXTRACT(EPOCH FROM (finished_at - claimed_at))
                       ) FILTER (WHERE claimed_at IS NOT NULL AND finished_at IS NOT NULL
                                   AND finished_at >= claimed_at)::double precision AS p95_sec
                FROM skill_gap_jobs
                WHERE created_at >= :start AND created_at < :end
                """;
        return jdbc.queryForObject(sql, params(window, zone), (rs, row) -> new AiSlaRow(
                rs.getLong("total_jobs"),
                rs.getLong("succeeded_jobs"),
                rs.getLong("failed_jobs"),
                rs.getLong("degraded_jobs"),
                rs.getObject("avg_sec", Double.class),
                rs.getObject("p95_sec", Double.class)
        ));
    }

    public List<FailureRow> failureCodes(Window window, ZoneId zone) {
        String sql = """
                SELECT coalesce(nullif(btrim(failure_code), ''), 'UNKNOWN') AS code,
                       count(*) AS cnt
                FROM skill_gap_jobs
                WHERE status = 'FAILED'
                  AND created_at >= :start AND created_at < :end
                GROUP BY 1
                ORDER BY cnt DESC, code ASC
                LIMIT 8
                """;
        return jdbc.query(sql, params(window, zone), (rs, row) -> new FailureRow(
                rs.getString("code"),
                rs.getLong("cnt")
        ));
    }

    private MapSqlParameterSource params(Window window, ZoneId zone) {
        return new MapSqlParameterSource()
                .addValue("start", window.start().atStartOfDay(zone).toOffsetDateTime())
                .addValue("end", window.end().atStartOfDay(zone).toOffsetDateTime());
    }

    public record FunnelCounts(long registered, long profiled, long interviewed, long planned, long practiced, long reinterviewed) {}
    public record ReadinessRow(Double avgReadiness, long scoredSessions, long low, long mid, long good, long high,
                               long retakeProfiles, Double firstAvg, Double latestAvg, Double avgDelta, long improvedProfiles) {}
    public record DrillSummaryRow(long totalAttempts, long submittedAttempts, long gradedAttempts, long totalCorrect,
                                  long totalQuestions, long publishedQuestions, long totalTasks, long doneTasks) {}
    public record SkillDrillRow(String skill, long attempts, long submitted, long totalCorrect, long totalQuestions) {}
    public record HrEvalSummaryRow(long totalEvaluations, Double avgScore) {}
    public record HrStageRow(String stage, long count, Double avgScore) {}
    public record ModeRow(String mode, long sessions, long completed, Double avgReadiness, Double avgDuration) {}
    public record AiSlaRow(long totalJobs, long succeededJobs, long failedJobs, long degradedJobs, Double avgSec, Double p95Sec) {}
    public record FailureRow(String code, long count) {}
}
