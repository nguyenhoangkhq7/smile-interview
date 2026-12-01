package fit.iuh.modules.application;

import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_criteria")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileCriterion {

    @Id
    private UUID id;

    @Column(name = "profile_objective_id", nullable = false)
    private UUID profileObjectiveId;

    @Column(name = "criterion_code", nullable = false, length = 128)
    private String criterionCode;

    @Column(name = "description", columnDefinition = "text", nullable = false)
    private String description;

    @Column(name = "is_essential", nullable = false)
    private boolean isEssential;

    @Column(name = "at_target_anchor", columnDefinition = "text")
    private String atTargetAnchor;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
