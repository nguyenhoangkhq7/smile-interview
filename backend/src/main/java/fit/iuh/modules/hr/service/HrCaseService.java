package fit.iuh.modules.hr.service;

import fit.iuh.modules.hr.dto.HrDtos.*;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.UUID;

@Service
@RequiredArgsConstructor
public class HrCaseService {
    private final HrCaseRepository cases;
    private final HrScoringService scoring;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Detail detail(UUID id) { return view(cases.require(id, false)); }

    @Transactional
    public Detail assign(UUID id, Assignment input, UUID actor) {
        cases.require(id, true);
        if (input.reviewerId() != null && !cases.canAssign(input.reviewerId())) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Người phụ trách phải là tài khoản HR đang hoạt động.");
        }
        cases.assign(id, input.reviewerId(), actor);
        return view(cases.require(id, false));
    }

    @Transactional
    public Detail decide(UUID id, DecisionInput input, UUID actor) {
        cases.require(id, true);
        cases.decide(id, input, actor);
        return view(cases.require(id, false));
    }

    @Transactional
    public Detail finding(UUID id, FindingInput input, UUID actor) {
        requireAnalysis(cases.require(id, true));
        if (!cases.saveFinding(id, input, actor)) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy kỹ năng của hồ sơ.");
        }
        return view(cases.require(id, false));
    }

    static void requireAnalysis(HrCaseRepository.CaseRow row) {
        if (row.item().analysis().status() != AnalysisStatus.READY) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Hãy chờ có kết quả phân tích CV/JD.");
        }
    }

    private Detail view(HrCaseRepository.CaseRow row) {
        var report = scoring.report(row);
        UUID id = row.item().id();
        return new Detail(row.item(), cases.documents(id), scoring.score(report), scoring.skills(row, report),
                scoring.interview(id), row.decision());
    }
}
