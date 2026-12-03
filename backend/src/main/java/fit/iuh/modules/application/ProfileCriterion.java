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

    @Column(name = "criterion_code", columnDefinition = "text")
    private String criterionCode;

    @Column(name = "description", columnDefinition = "text")
    private String description;

    @Column(name = "is_essential")
    private Boolean isEssential;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
