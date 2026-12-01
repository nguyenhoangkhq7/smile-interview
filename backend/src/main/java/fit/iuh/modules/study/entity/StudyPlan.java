package fit.iuh.modules.study.entity;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;

public record StudyPlan(Long id, UUID applicationProfileId, UUID sourceSessionId, String title, String description,
                        BigDecimal targetCompletionPercent, LocalDate targetDate, String status,
                        Instant createdAt, Instant updatedAt) {}
