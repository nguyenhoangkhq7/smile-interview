package fit.iuh.modules.study.entity;

import java.time.Instant;

public record StudyTask(long id, long planId, String skillId, String title, String notes, String status, int sortOrder,
                        Instant completedAt, Instant createdAt, Instant updatedAt, Long parentTaskId,
                        String gapSourceSkillId, String gapSourceSessionId, Integer gapSourceAttemptNumber,
                        String gapSourceObjectiveId) {}
