package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.SkillExtractionType;
import fit.iuh.modules.application.AnalysisEnums.SkillExtractionTypeConverter;
import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_cv_skills")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileCvSkill {

    @Id
    private UUID id;

    @Column(name = "application_profile_id", nullable = false)
    private UUID applicationProfileId;

    @Column(name = "skill_code", nullable = false, length = 128)
    private String skillCode;

    @Column(name = "skill_name", length = 255)
    private String skillName;

    @Convert(converter = SkillExtractionTypeConverter.class)
    @Column(name = "skill_type", nullable = false, length = 32)
    private SkillExtractionType skillType;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
