package fit.iuh.modules.admin.reports.dto;

import java.time.Instant;
import java.util.List;

public final class AdminReportsDtos {
    private AdminReportsDtos() {}

    public record FunnelStep(String key, String label, long users, Double conversionRate) {}

    public record ScoreBucket(String label, long count, double percentage) {}

    public record ReadinessImpact(
            Double avgReadiness,
            long scoredSessions,
            long retakeProfiles,
            Double firstAttemptAvg,
            Double latestAttemptAvg,
            Double avgDelta,
            long improvedProfiles,
            List<ScoreBucket> histogram
    ) {}

    public record SkillDrillStat(String skill, long attempts, long submitted, Double accuracyRate) {}

    public record DrillInsights(
            long totalAttempts,
            long submittedAttempts,
            long gradedAttempts,
            Double accuracyRate,
            long publishedQuestions,
            long studyTasksTotal,
            long studyTasksDone,
            Double taskCompletionRate,
            List<SkillDrillStat> topSkills
    ) {}

    public record HrStageScore(String stage, String label, long count, Double avgScore) {}

    public record ModeComparison(
            String mode,
            long sessions,
            long completed,
            Double completionRate,
            Double avgReadiness,
            Double avgDurationSeconds
    ) {}

    public record QualityStats(
            long hrEvaluations,
            Double avgHrScore,
            Double avgDurationSeconds,
            List<HrStageScore> hrStageScores,
            List<ModeComparison> modeComparison
    ) {}

    public record FailureStat(String code, long count, double percentage) {}

    public record AiSlaStats(
            long totalJobs,
            long succeededJobs,
            long failedJobs,
            long degradedJobs,
            Double successRate,
            Double degradedRate,
            Double avgProcessingSeconds,
            Double p95ProcessingSeconds,
            List<FailureStat> failureCodes
    ) {}

    public record Report(
            String range,
            Instant generatedAt,
            List<FunnelStep> funnel,
            ReadinessImpact readiness,
            DrillInsights drills,
            QualityStats quality,
            AiSlaStats aiSla
    ) {}
}
