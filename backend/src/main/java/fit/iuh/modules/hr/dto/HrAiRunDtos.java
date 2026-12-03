package fit.iuh.modules.hr.dto;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

public final class HrAiRunDtos {
    private HrAiRunDtos() {}

    public enum Kind { ANALYSIS, INTERVIEW }

    public record Run(UUID id, String status, OffsetDateTime startedAt, OffsetDateTime finishedAt,
                      Integer attemptNumber) {}

    public record Page(List<Run> items, boolean hasMore) {}

    // Keep HTTP DTOs independent of Jackson 2/3 tree implementations.
    public record Analysis(List<Map<String, Object>> cvSkills, List<Map<String, Object>> jdSkills,
                           List<Map<String, Object>> gaps, Map<String, Object> scoring,
                           Double matchingScore, Boolean degraded) {}

    public record Result(Analysis analysis, List<Question> questions) {}

    public record Question(String id, int number, String text, String mode, Integer depth,
                           String objective, OffsetDateTime generatedAt) {}
}
