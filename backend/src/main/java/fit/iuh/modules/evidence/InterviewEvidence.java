package fit.iuh.modules.evidence;

import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "interview_evidences")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class InterviewEvidence {

    @Id
    private UUID id;

    @Column(name = "turn_id", nullable = false)
    private UUID turnId;

    @Column(name = "profile_criterion_id")
    private UUID profileCriterionId;

    @Column(name = "criterion_code", nullable = false, length = 128)
    private String criterionCode;

    @Column(name = "observation", nullable = false, length = 32)
    private String observation;

    @Column(name = "performance", nullable = false, length = 32)
    private String performance;

    @Column(name = "response_excerpt", columnDefinition = "text", nullable = false)
    private String responseExcerpt;

    @Column(name = "rationale", columnDefinition = "text")
    private String rationale;

    @Column(name = "question_depth")
    private Short questionDepth;

    @Column(name = "question_difficulty")
    private Short questionDifficulty;

    @Column(name = "evidence_role", length = 16)
    private String evidenceRole;

    @Column(name = "variant_id", columnDefinition = "text")
    private String variantId;

    @Column(name = "is_independent", nullable = false)
    private boolean isIndependent;

    @Column(name = "is_extension", nullable = false)
    private boolean isExtension;

    @Column(name = "explicit_inability", nullable = false)
    private boolean explicitInability;

    @Column(name = "evidence_scope", length = 255)
    private String evidenceScope;
}
