package fit.iuh.modules.application;

import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_evidence_texts")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileEvidenceText {

    public enum Kind {
        SKILL_JD,
        CV_SKILL,
        ELIGIBILITY_CV,
        TASK_EVIDENCE,
        TASK_OUTCOME,
        TASK_VERIFY,
        OBJECTIVE_DEPTH,
        OBJECTIVE_JD
    }

    @Id
    private UUID id;

    @Column(name = "profile_skill_id")
    private UUID profileSkillId;

    @Column(name = "cv_skill_id")
    private UUID cvSkillId;

    @Column(name = "eligibility_condition_id")
    private UUID eligibilityConditionId;

    @Column(name = "skill_task_id")
    private UUID skillTaskId;

    @Column(name = "profile_objective_id")
    private UUID profileObjectiveId;

    @Enumerated(EnumType.STRING)
    @Column(name = "kind", nullable = false, length = 16)
    private Kind kind;

    @Column(name = "content", columnDefinition = "text", nullable = false)
    private String content;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
