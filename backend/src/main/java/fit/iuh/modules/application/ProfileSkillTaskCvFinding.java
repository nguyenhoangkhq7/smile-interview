package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.TaskCvFindingKind;
import jakarta.persistence.*;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "profile_skill_task_cv_findings")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileSkillTaskCvFinding {

    @Id
    private UUID id;

    @Column(name = "skill_task_id", nullable = false)
    private UUID skillTaskId;

    @Enumerated(EnumType.STRING)
    @Column(name = "finding_kind", nullable = false, length = 16)
    private TaskCvFindingKind findingKind;

    @Column(name = "statement", columnDefinition = "text", nullable = false)
    private String statement;

    @Column(name = "cv_quote", columnDefinition = "text", nullable = false)
    private String cvQuote;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;
}
