package fit.iuh.modules.hr.service;

import fit.iuh.modules.hr.dto.HrStageEvaluationDtos.EvaluationItem;
import fit.iuh.modules.hr.dto.HrStageEvaluationDtos.SaveEvaluationInput;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import fit.iuh.modules.hr.repository.HrStageEvaluationRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class HrStageEvaluationService {
    private final HrCaseRepository cases;
    private final HrStageEvaluationRepository evaluations;

    @Transactional(readOnly = true)
    public List<EvaluationItem> list(UUID profileId) {
        cases.require(profileId, false);
        return evaluations.findByProfile(profileId);
    }

    @Transactional
    public List<EvaluationItem> save(UUID profileId, SaveEvaluationInput input, UUID reviewerId) {
        cases.require(profileId, true);
        evaluations.upsert(profileId, input.stage(), input.score(), input.comment(), reviewerId);
        return evaluations.findByProfile(profileId);
    }
}
