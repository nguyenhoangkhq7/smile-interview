package fit.iuh.modules.evidence;

import jakarta.persistence.*;
import lombok.*;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "interview_objective_assessments")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class InterviewObjectiveAssessment {

    @Id
    private UUID id;

    @Column(name = "session_id", nullable = false)
    private UUID sessionId;

    @Column(name = "profile_objective_id")
    private UUID profileObjectiveId;

    @Column(name = "skill_code", nullable = false, length = 128)
    private String skillCode;

    @Column(name = "objective_code", nullable = false, length = 128)
    private String objectiveCode;

    @Column(name = "assessment", nullable = false, length = 32)
    private String assessment;

    @Column(name = "lifecycle", length = 32)
    private String lifecycle;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    @PrePersist
    @PreUpdate
    protected void onTouch() {
        if (updatedAt == null) {
            updatedAt = Instant.now();
        }
    }
}
