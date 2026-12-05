package fit.iuh.modules.study.drill;

import jakarta.validation.constraints.*;
import java.util.List;
import java.util.UUID;

public final class DrillTypes {
    private DrillTypes() {}
    public enum Kind { LOG, METRIC, GUIDED, QUIZ }
    public enum Verdict { APPROVED, REJECTED }
    public record TemplateInput(@NotBlank @Size(max=128) String skill, @NotBlank @Size(max=1000) String objective,
                                @NotNull Kind kind, boolean published, @Min(0) int revision,
                                @Size(max=4) List<@NotBlank @Size(max=300) String> choices,
                                @Min(0) @Max(3) Integer correctIndex,
                                @Size(max=1000) String explanation) {}
    public record Template(long id, String skill, String objective, Kind kind, boolean published,
                           int revision, int rejectedGenerations, boolean editable,
                           List<String> choices, Integer correctIndex, String explanation) {}
    public record SuggestRequest(@NotBlank @Size(max=128) String skill, @Size(max=500) String topic) {}
    public record QuizSuggestion(String question, List<String> choices, int correctIndex, String explanation) {}
    public record Start(@NotNull UUID requestId, Long templateId) {}
    public record Answer(@NotNull @Size(max=10) List<@NotNull Integer> choices, @Size(max=4000) String reflection) {}
    public record Preview(@NotBlank @Size(max=1600) String source) {}
    public record Review(@NotNull Verdict verdict, @NotBlank @Size(max=1000) String note, String previousReview) {}
    public record Criterion(long itemId, String description, String goal, Integer depth, List<String> feedback) {}
    public record Task(long id, UUID profileId, String skill, String objective, String source, Criterion criterion) {}
    public record Question(String prompt, List<String> choices, int correct, String explanation) {}
    public record Exercise(Kind kind, String model, String material, List<Question> questions, List<String> checklist) {}
    public record PublicQuestion(String prompt, List<String> choices, Integer selected, Integer correct, String explanation) {}
    public record Attempt(UUID id, String skill, String objective, Kind kind, String material, String source,
                          List<PublicQuestion> questions, List<String> checklist, String reflection,
                          Integer score, String createdAt, String submittedAt, String review) {}
    public record Quality(long generated, long approved, long rejected, long pending) {}
    public record StaffAttempt(Attempt attempt, String model, String note, String reviewedAt, Long templateId, Integer revision) {}
    public record Workspace(List<Template> templates, List<Attempt> attempts, Attempt currentAttempt, String criterion) {}
}
