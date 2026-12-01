package fit.iuh.modules.application;

import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_objectives")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileObjective {

    @Id
    private UUID id;

    @Column(name = "application_profile_id", nullable = false)
    private UUID applicationProfileId;

    @Column(name = "skill_code", nullable = false, length = 128)
    private String skillCode;

    @Column(name = "objective_code", nullable = false, length = 128)
    private String objectiveCode;

    @Column(name = "claim", columnDefinition = "text", nullable = false)
    private String claim;

    @Column(name = "target_depth", nullable = false)
    private short targetDepth;

    @Column(name = "extension_depth")
    private Short extensionDepth;

    @Column(name = "rubric_fingerprint", length = 128)
    private String rubricFingerprint;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
