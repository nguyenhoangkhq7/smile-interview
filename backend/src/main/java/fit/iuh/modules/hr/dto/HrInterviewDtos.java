package fit.iuh.modules.hr.dto;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

public final class HrInterviewDtos {
    private HrInterviewDtos() {}

    public enum TurnStatus { WAITING_FOR_ANSWER, GRADING, GRADED, GRADING_FAILED, UNASSESSED }

    public record Snapshot(String revision, String candidate, String position, Interview interview) {}

    public record Interview(UUID id, int attempt, String purpose, String status, OffsetDateTime startedAt,
                            OffsetDateTime endedAt, boolean preparingQuestion, List<Turn> turns) {}

    public record Turn(String id, int number, String mode, String question, String answer, String submittedCode,
                       TurnStatus status, String feedback, CodeChecks codeChecks, List<Evidence> evidence) {}

    public record CodeChecks(int passed, int total) {}

    public record Evidence(String criterion, String observation, String performance, String excerpt, String rationale) {}
}
