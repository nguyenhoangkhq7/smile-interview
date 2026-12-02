package fit.iuh.modules.hr.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

public final class HrDtos {
    private HrDtos() {}

    public enum Finding { SUFFICIENT, VERIFY, REANALYZE }
    public enum Decision { NEXT_ROUND, MORE_ASSESSMENT, STOP }
    public enum WhenMissing { VERIFY, NONE }
    public enum QueueFilter { ALL, OPEN, DECIDED }
    public enum AnalysisStatus { WAITING, PENDING, RUNNING, FAILED, READY }
    public record AnalysisProgress(AnalysisStatus status, String phase, String step) {}
    public record Sharing(boolean shared) {}
    public record Reviewer(UUID id, String name) {}
    public record Assignment(@JsonProperty(value = "reviewerId", required = true) UUID reviewerId) {}
    public record DecisionInput(@NotNull Decision decision, @NotBlank @Size(max = 1000) String reason) {}
    public record FindingInput(@NotBlank @Size(max = 128) String skillId, @NotNull Finding finding) {}
    public record DecisionRecord(Decision decision, String reason, String reviewer, OffsetDateTime decidedAt) {}
    public record QueueItem(UUID id, String candidate, String position, String company,
                            Double matchingScore, OffsetDateTime sharedAt, Reviewer assignee, Decision decision,
                            AnalysisProgress analysis) {}
    public record Page(List<QueueItem> items, long total) {}
    public record Skill(String id, String name, String alignment, String matchedSkill, Double required,
                        Double weight, Double priority, Double estimated, Double similarity, Double transfer,
                        Double gap, Double coverage, List<String> cvExcerpts, List<String> jdExcerpts, Finding finding) {}
    public record Documents(String cvName, String cvText, String jdName, String jdText) {}
    public record Mark(String skillId, String question, String excerpt, String criterion, String rationale,
                       String observation, String performance) {}
    public record Interview(Integer attempt, Integer readiness, int weightedMet, int weightedTotal, List<Mark> evidence) {}
    public record Score(String method, boolean degraded, Double weightTotal, Double weightedCoverage) {}
    public record Detail(QueueItem item, Documents documents, Score score, List<Skill> skills,
                         Interview interview, DecisionRecord decision) {}
    public record Rule(@NotBlank @Size(max = 128) String skillId,
                       @NotNull @DecimalMin("1") @DecimalMax("5") Double required,
                       @NotNull @DecimalMin("0") @DecimalMax("1") Double weight,
                       @NotNull WhenMissing whenMissing) {}
    public record Rules(@NotNull @Size(max = 200) List<@NotNull @Valid Rule> rules) {}
    public record SaveRules(@NotNull @Min(0) Integer revision, @NotNull @Size(max = 200) List<@NotNull @Valid Rule> rules,
                            boolean apply) {}
    public record ComparedSkill(String id, String name, Rule applied, Rule draft,
                                Double appliedGap, Double draftGap, Double appliedPriority, Double draftPriority,
                                boolean appliedVerify, boolean draftVerify) {}
    public record Comparison(int revision, int appliedVersion, List<Rule> draftRules, Double appliedCoverage,
                             Double draftCoverage, List<ComparedSkill> skills) {}
}
