package fit.iuh.modules.admin.hrresults.dto;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

public final class AdminHrResultsDtos {
    private AdminHrResultsDtos() {}

    public record StageAverage(
            String stage,
            long count,
            Double avgScore
    ) {}

    public record Summary(
            long totalEvaluations,
            long evaluatedProfiles,
            Double overallAvgScore,
            List<StageAverage> stageAverages,
            long systemPresets,
            long customPresets,
            long hrDrillsTotal,
            long hrDrillsPublished
    ) {}

    public record StageEvaluationItem(
            UUID id,
            UUID profileId,
            String profileTitle,
            String roleTitle,
            String company,
            String candidateName,
            String candidateEmail,
            String stage,
            int score,
            String comment,
            String reviewerName,
            String reviewerEmail,
            Instant reviewedAt
    ) {}

    public record InterviewPresetItem(
            String presetKey,
            String label,
            boolean custom,
            int revision,
            String interactionMode,
            String sessionPurpose,
            String focusedQuestionMode,
            int maxQuestions,
            int durationSeconds,
            int maxQuestionsPerObjective,
            boolean includeMasteredSkills,
            boolean includeBehavioralInMixed
    ) {}

    public record HrDrillItem(
            long id,
            String skill,
            String objective,
            String kind,
            boolean published,
            int revision,
            String choiceA,
            String choiceB,
            String choiceC,
            String choiceD,
            Integer correctIndex,
            String explanation,
            String ownerName,
            String ownerEmail,
            long attempts
    ) {}

    public record HrResultsResponse(
            Instant generatedAt,
            Summary summary,
            List<StageEvaluationItem> evaluations,
            List<InterviewPresetItem> presets,
            List<HrDrillItem> hrDrills
    ) {}
}
