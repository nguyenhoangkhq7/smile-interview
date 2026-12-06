package fit.iuh.modules.admin.interviews.model;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

public record InterviewAuditBundle(
        InterviewAuditRequest request,
        Instant generatedAt,
        RuntimeModels runtimeModels,
        List<ProfileItem> profiles,
        List<SkillItem> skills,
        List<TaskItem> tasks,
        List<EligibilityItem> eligibilities,
        List<SessionItem> sessions,
        List<RubricCriterionItem> rubricCriteria,
        List<TurnItem> turns,
        List<EvidenceItem> evidences) {

    public record PreviewSummary(
            String scope,
            String dataset,
            String filename,
            String contentType,
            int profileCount,
            int sessionCount,
            long turnCount,
            long skillCount,
            long taskCount,
            long eligibilityCount,
            long estimatedBytes,
            List<String> warnings) {}

    public record RuntimeModels(
            Long activeRevision,
            String interviewModel,
            String fastModel,
            String matchingModel,
            String verifierModel,
            String skillGapModel,
            String embeddingModel) {}

    public record ProfileItem(
            String shortCode,
            UUID profileId,
            String status,
            String candidateRef,
            String roleTitle,
            String company,
            Instant createdAt,
            Instant analyzedAt,
            Long runtimeRevision,
            Boolean degraded,
            String scoringMethod,
            BigDecimal matchingScore,
            BigDecimal scoringWeightTotal,
            BigDecimal scoringWeightedCoverage,
            String eligibilityState,
            String cvSkillsJson,
            String cvFilename,
            String jdTitle,
            String cvText,
            String jdText) {

        public String cvDocRef() {
            return cvText == null || cvText.isBlank() ? "" : "documents/" + shortCode + "_CV.txt";
        }

        public String jdDocRef() {
            return jdText == null || jdText.isBlank() ? "" : "documents/" + shortCode + "_JD.txt";
        }
    }

    public record SkillItem(
            String profileCode,
            UUID profileId,
            String candidateRef,
            String roleTitle,
            Instant createdAt,
            Long runtimeRevision,
            Boolean degraded,
            String scoringMethod,
            BigDecimal matchingScore,
            String eligibilityState,
            String jdSkillId,
            String jdSkillName,
            String semanticAlignment,
            String matchedCvSkillId,
            String matchedCvSkillName,
            Double requiredProficiency,
            Double estimatedProficiency,
            Double semanticSimilarity,
            Double transferScore,
            Double gapMagnitude,
            Double coverageScore,
            Double priority,
            Double importanceWeight,
            String jdTaskCoverage,
            String contextJob,
            List<String> cvEvidenceSpans,
            List<String> jdEvidenceSpans,
            String jobTasksSummaryForHr,
            String cvReviewSummaryForHr,
            String cvText,
            String jdText) {}

    public record TaskItem(
            String profileCode,
            UUID profileId,
            String jdSkillId,
            String jdSkillName,
            String taskId,
            String requirementKind,
            Double requiredLevel,
            String levelBasis,
            Integer sourceStart,
            List<String> evidenceSpans,
            List<String> sourceOutcomes,
            String cvReviewStatus,
            List<String> demonstratedFindings,
            List<String> limitationFindings,
            List<String> needsVerification) {}

    public record EligibilityItem(
            String profileCode,
            UUID profileId,
            String roleTitle,
            String recordType,
            String conditionCode,
            String conditionType,
            String priority,
            String status,
            String jdQuote,
            List<String> cvQuotes,
            String reason) {}

    public record SessionItem(
            String shortCode,
            String profileCode,
            UUID sessionId,
            UUID profileId,
            Integer attemptNumber,
            String candidateRef,
            String roleTitle,
            String company,
            String rawStatus,
            String adminStatus,
            String terminationReason,
            String sessionPurpose,
            String interactionMode,
            String configMode,
            String configFocusedMode,
            Integer configMaxQuestions,
            Integer configDurationSeconds,
            Integer configMaxPerObjective,
            Double policyCoreImportance,
            Integer policyMinFailureContexts,
            Boolean policyAllowExtensionProbes,
            Integer policyFallbackDepth,
            Integer blueprintRevision,
            Instant createdAt,
            Instant startedAt,
            Instant endedAt,
            Long actualDurationSeconds,
            int answeredTurnsCount,
            boolean hasUnassessedSubmission,
            Long analysisRuntimeRevision,
            Boolean analysisDegraded,
            BigDecimal matchingScore,
            Integer weightedReadinessPercent,
            String openingText,
            String candidateIntroduction,
            String coachingSummary) {}

    public record RubricCriterionItem(
            String sessionCode,
            UUID sessionId,
            String objectiveId,
            String skillId,
            String claim,
            String requirementKind,
            Integer targetDepth,
            Integer extensionDepth,
            Boolean isCore,
            Double importanceWeight,
            String objectiveLifecycle,
            String objectiveExcludedReason,
            String objectiveStopReason,
            String objectiveAssessment,
            List<String> objectiveStrengths,
            List<String> objectiveWeaknesses,
            String criterionId,
            Boolean essential,
            String description,
            String belowTarget,
            String atTarget,
            String aboveTarget,
            String expectedEvidence,
            String criterionAssessment,
            Boolean criterionHinted,
            Boolean criterionTransferVerified,
            Integer criterionTurnsSpent,
            String criterionStopReason) {}

    public record ClarificationItem(String kind, String question, String answer) {}

    public record TurnItem(
            String sessionCode,
            String profileCode,
            UUID sessionId,
            UUID profileId,
            String candidateRef,
            String roleTitle,
            String rawStatus,
            String adminStatus,
            String terminationReason,
            String sessionPurpose,
            Integer attemptNumber,
            String interactionMode,
            Instant sessionCreatedAt,
            Long analysisRuntimeRevision,
            Boolean analysisDegraded,
            BigDecimal matchingScore,
            Integer weightedReadinessPercent,
            Integer configMaxQuestions,
            String configFocusedMode,
            int turnIndex,
            String turnId,
            boolean isPending,
            String objectiveId,
            String skillId,
            String skillDisplayName,
            String objectiveClaim,
            Integer objectiveTargetDepth,
            String objectiveCriteriaSummary,
            String rubricAnchorsForHr,
            String action,
            String practiceStep,
            String questionMode,
            Integer questionDepth,
            List<String> targetCriterionIds,
            String evidenceScope,
            String probeReason,
            String turnIntroduction,
            String questionText,
            boolean requiresCode,
            List<ClarificationItem> clarifications,
            String answerText,
            String submittedCode,
            String voiceTranscript,
            String codingLanguage,
            Integer codingPassed,
            Integer codingTotal,
            String codingCompileError,
            List<String> codingHiddenFailed,
            boolean explicitInability,
            String inabilityExcerpt,
            String turnFeedback,
            String requirementChecksJson,
            List<String> reviewGaps,
            String reviewReferenceAnswer,
            String objectiveAssessment,
            List<String> objectiveStrengths,
            List<String> objectiveWeaknesses,
            List<EvidenceItem> evidences) {

        public long clarifyPromptCount() {
            return clarifications.stream().filter(c -> !"HINT".equalsIgnoreCase(c.kind())).count();
        }

        public long hintCount() {
            return clarifications.stream().filter(c -> "HINT".equalsIgnoreCase(c.kind())).count();
        }
    }

    public record EvidenceItem(
            String sessionCode,
            UUID sessionId,
            int turnIndex,
            String turnId,
            String objectiveId,
            String skillId,
            String criterionId,
            String criterionDescription,
            boolean isSecondary,
            String depthRole,
            Integer questionDepth,
            String observation,
            String performance,
            boolean isIndependent,
            boolean isExtension,
            boolean explicitInability,
            String evidenceScope,
            String responseExcerpt,
            String rationale) {}
}
