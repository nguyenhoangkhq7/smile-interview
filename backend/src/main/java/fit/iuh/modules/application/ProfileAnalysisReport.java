package fit.iuh.modules.application;

import fit.iuh.modules.application.AnalysisEnums.EligibilityState;
import fit.iuh.modules.application.AnalysisEnums.EligibilityStateConverter;
import fit.iuh.modules.application.AnalysisEnums.ScoringMethod;
import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

@Embeddable
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProfileAnalysisReport {

    @Column(name = "analysis_matching_score", precision = 5, scale = 4)
    private BigDecimal matchingScore;

    @Column(name = "analysis_degraded")
    private Boolean degraded;

    @Enumerated(EnumType.STRING)
    @Column(name = "analysis_scoring_method", length = 32)
    private ScoringMethod scoringMethod;

    @Column(name = "analysis_scoring_weight_total", precision = 10, scale = 4)
    private BigDecimal scoringWeightTotal;

    @Column(name = "analysis_scoring_weighted_coverage", precision = 10, scale = 4)
    private BigDecimal scoringWeightedCoverage;

    @Convert(converter = EligibilityStateConverter.class)
    @Column(name = "analysis_eligibility_state", length = 32)
    private EligibilityState eligibilityState;

    @Column(name = "analysis_input_key", length = 64)
    private String inputKey;

    @Column(name = "analysis_runtime_revision")
    private Long runtimeRevision;

    @Column(name = "analysis_analyzed_at")
    private Instant analyzedAt;

    @Column(name = "analysis_version")
    private UUID version;

    public boolean isDegraded() {
        return Boolean.TRUE.equals(degraded);
    }
}
