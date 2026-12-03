package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.*;
import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_eligibility_conditions")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileEligibilityCondition {

    @Id
    private UUID id;

    @Column(name = "application_profile_id", nullable = false)
    private UUID applicationProfileId;

    @Column(name = "condition_code", nullable = false, length = 64)
    private String conditionCode;

    @Convert(converter = EligibilityConditionTypeConverter.class)
    @Column(name = "condition_type", nullable = false, length = 32)
    private EligibilityConditionType conditionType;

    @Convert(converter = EligibilityPriorityConverter.class)
    @Column(name = "priority", nullable = false, length = 32)
    private EligibilityPriority priority;

    @Column(name = "jd_quote", nullable = false, columnDefinition = "text")
    private String jdQuote;

    @Convert(converter = EligibilityDecisionConverter.class)
    @Column(name = "status", nullable = false, length = 32)
    private EligibilityDecision status;

    @Column(name = "reason", nullable = false, columnDefinition = "text")
    private String reason;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
