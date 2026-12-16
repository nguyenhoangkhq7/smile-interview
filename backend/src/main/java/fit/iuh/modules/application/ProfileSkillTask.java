package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.TaskCvReviewStatus;
import fit.iuh.modules.application.AnalysisEnums.TaskLevelBasis;
import fit.iuh.modules.application.AnalysisEnums.TaskRequirementKind;
import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.util.UUID;

@Entity
@Table(name = "profile_skill_tasks")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileSkillTask {

    @Id
    private UUID id;

    @Column(name = "profile_skill_id", nullable = false)
    private UUID profileSkillId;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "profile_skill_id", insertable = false, updatable = false)
    private ProfileSkill profileSkill;

    @Column(name = "task_code", nullable = false, length = 128)
    @Builder.Default
    private String taskCode = "";

    @Column(name = "required_level", precision = 4, scale = 2)
    private BigDecimal requiredLevel;

    @Enumerated(EnumType.STRING)
    @Column(name = "requirement_kind", nullable = false, length = 32)
    @Builder.Default
    private TaskRequirementKind requirementKind = TaskRequirementKind.UNSPECIFIED;

    @Enumerated(EnumType.STRING)
    @Column(name = "level_basis", nullable = false, length = 32)
    @Builder.Default
    private TaskLevelBasis levelBasis = TaskLevelBasis.INFERRED;

    @Column(name = "source_start")
    private Integer sourceStart;

    @Enumerated(EnumType.STRING)
    @Column(name = "cv_review_status", length = 32)
    private TaskCvReviewStatus cvReviewStatus;

    @Column(name = "cv_suggestion", columnDefinition = "text")
    private String cvSuggestion;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;

}
