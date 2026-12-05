package fit.iuh.modules.study.entity;

import java.time.Instant;

public record StudyTaskChecklistItem(long id, long taskId, String content, boolean isCompleted, int sortOrder,
                                     Instant completedAt, Instant createdAt, Instant updatedAt,
                                     String sourceCriterionId, String sourceSessionId, Integer sourceAttemptNumber,
                                     RecheckState recheckState) {
    public enum RecheckState {
        STUDYING, READY, FOLLOW_UP, VERIFIED;

        public boolean canStart() { return this == READY || this == FOLLOW_UP; }
    }
}
