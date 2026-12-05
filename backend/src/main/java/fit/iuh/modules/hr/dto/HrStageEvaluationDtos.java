package fit.iuh.modules.hr.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.time.Instant;

public final class HrStageEvaluationDtos {
    private HrStageEvaluationDtos() {}

    public enum Stage {
        SKILL_EXTRACTION,
        SKILL_GAP,
        QUESTION_GENERATION,
        INTERVIEW_PERFORMANCE
    }

    public record EvaluationItem(
            Stage stage,
            int score,
            String comment,
            String reviewerName,
            String reviewerEmail,
            Instant reviewedAt
    ) {}

    public record SaveEvaluationInput(
            @NotNull Stage stage,
            @NotNull @Min(1) @Max(5) Integer score,
            @Size(max = 2000) String comment
    ) {}
}
