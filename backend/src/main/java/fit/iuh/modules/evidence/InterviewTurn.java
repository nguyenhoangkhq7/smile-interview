package fit.iuh.modules.evidence;

import jakarta.persistence.*;
import lombok.*;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "interview_turns")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class InterviewTurn {

    @Id
    private UUID id;

    @Column(name = "session_id", nullable = false)
    private UUID sessionId;

    @Column(name = "external_turn_id", nullable = false, length = 128)
    private String externalTurnId;

    @Column(name = "turn_index", nullable = false)
    private int turnIndex;

    @Column(name = "profile_objective_id")
    private UUID profileObjectiveId;

    @Column(name = "objective_code", length = 128)
    private String objectiveCode;

    @Column(name = "question_mode", length = 32)
    private String questionMode;

    @Column(name = "question_depth")
    private Short questionDepth;

    @Column(name = "question_difficulty")
    private Short questionDifficulty;

    @Column(name = "evidence_role", length = 16)
    private String evidenceRole;

    @Column(name = "variant_id", columnDefinition = "text")
    private String variantId;

    @Column(name = "action", length = 32)
    private String action;

    @Column(name = "question_text", columnDefinition = "text", nullable = false)
    private String questionText;

    @Column(name = "answer_text", columnDefinition = "text")
    private String answerText;

    @Column(name = "submitted_code", columnDefinition = "text")
    private String submittedCode;

    @Column(name = "feedback_text", columnDefinition = "text")
    private String feedbackText;

    @Column(name = "is_pending", nullable = false)
    private boolean isPending;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) {
            createdAt = Instant.now();
        }
    }
}
