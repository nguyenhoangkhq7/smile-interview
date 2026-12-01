package fit.iuh.modules.application;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.math.BigDecimal;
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

    @Column(name = "matched_cv_skill_name", length = 255)
    private String matchedCvSkillName;

    @Column(name = "semantic_alignment", nullable = false, length = 32)
    private String semanticAlignment;

    @Column(name = "required_proficiency", precision = 4, scale = 2)
    private BigDecimal requiredProficiency;

    @Column(name = "importance_weight", nullable = false, precision = 5, scale = 4)
    private BigDecimal importanceWeight;

    @Column(name = "is_core", insertable = false, updatable = false)
    private boolean isCore;

    @Column(name = "priority", precision = 8, scale = 4)
    private BigDecimal priority;

    @Column(name = "context_job", columnDefinition = "text")
    private String contextJob;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "details_json", columnDefinition = "jsonb", nullable = false)
    private String detailsJson;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
