package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.JdTaskCoverage;
import fit.iuh.modules.application.AnalysisEnums.SemanticAlignment;
import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

@Entity
@Table(name = "profile_skills")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileSkill {

    @Id
    private UUID id;

    @Column(name = "application_profile_id", nullable = false)
    private UUID applicationProfileId;

    @Column(name = "skill_code", nullable = false, length = 128)
    private String skillCode;

    @Column(name = "skill_name", nullable = false, length = 255)
    private String skillName;

    @Column(name = "matched_cv_skill_id")
    private UUID matchedCvSkillId;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "matched_cv_skill_id", insertable = false, updatable = false)
    private ProfileCvSkill matchedCvSkill;

    @Enumerated(EnumType.STRING)
    @Column(name = "semantic_alignment", nullable = false, length = 32)
    @Builder.Default
    private SemanticAlignment semanticAlignment = SemanticAlignment.MISSING;

    @Column(name = "required_proficiency", precision = 4, scale = 2)
    private BigDecimal requiredProficiency;

    @Column(name = "importance_weight", nullable = false, precision = 5, scale = 4)
    private BigDecimal importanceWeight;

    @Column(name = "priority", precision = 8, scale = 4)
    private BigDecimal priority;

    @Column(name = "context_job", columnDefinition = "text")
    private String contextJob;

    @Enumerated(EnumType.STRING)
    @Column(name = "jd_task_coverage", length = 32)
    private JdTaskCoverage jdTaskCoverage;

    @Column(name = "estimated_proficiency", precision = 6, scale = 4)
    private BigDecimal estimatedProficiency;

    @Column(name = "semantic_similarity", precision = 6, scale = 4)
    private BigDecimal semanticSimilarity;

    @Column(name = "transfer_score", precision = 6, scale = 4)
    private BigDecimal transferScore;

    @Column(name = "gap_magnitude", precision = 6, scale = 4)
    private BigDecimal gapMagnitude;

    @Column(name = "coverage_score", precision = 6, scale = 4)
    private BigDecimal coverageScore;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;

    @OneToMany(mappedBy = "profileSkill", fetch = FetchType.LAZY, cascade = CascadeType.REMOVE, orphanRemoval = true)
    @OrderBy("sortOrder ASC, id ASC")
    @Builder.Default
    private List<ProfileSkillTask> tasks = new ArrayList<>();
}
