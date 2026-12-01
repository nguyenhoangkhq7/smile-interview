package fit.iuh.modules.study.entity;

import java.time.Instant;

public record StudyTaskResource(long id, long taskId, String title, String url, String fileName, Instant createdAt) {}
