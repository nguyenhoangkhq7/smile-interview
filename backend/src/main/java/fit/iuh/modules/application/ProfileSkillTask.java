package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.AnalysisEnums.TaskLevelBasis;
import fit.iuh.modules.application.AnalysisEnums.TaskRequirementKind;
import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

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

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "cv_review")
    private JsonNode cvReview;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;

}
