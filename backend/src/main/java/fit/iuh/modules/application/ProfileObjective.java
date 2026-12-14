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

    @Column(name = "blueprint_revision", nullable = false)
    private int blueprintRevision;

    @Column(name = "skill_code", columnDefinition = "text")
    private String skillCode;

    @Column(name = "objective_code", columnDefinition = "text")
    private String objectiveCode;

    @Column(name = "claim", columnDefinition = "text")
    private String claim;

    @Column(name = "target_depth")
    private Short targetDepth;

    @Column(name = "target_difficulty")
    private Short targetDifficulty;

    @Column(name = "extension_depth")
    private Short extensionDepth;

    @Column(name = "rubric_fingerprint", columnDefinition = "text")
    private String rubricFingerprint;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
