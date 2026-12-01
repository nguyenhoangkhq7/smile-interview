package fit.iuh.modules.study.entity;

import java.time.Instant;

public record StudyTaskChecklistItem(long id, long taskId, String content, boolean isCompleted, int sortOrder,
                                     Instant completedAt, Instant createdAt, Instant updatedAt,
                                     String sourceCriterionId, String sourceSessionId, Integer sourceAttemptNumber) {}
