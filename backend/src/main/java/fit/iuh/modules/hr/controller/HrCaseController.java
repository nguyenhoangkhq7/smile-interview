package fit.iuh.modules.hr.controller;

import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.hr.dto.HrAiRunDtos;
import fit.iuh.modules.hr.dto.HrDtos.*;
import fit.iuh.modules.hr.dto.HrStageEvaluationDtos;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import fit.iuh.modules.hr.service.HrAiRunService;
import fit.iuh.modules.hr.service.HrCaseService;
import fit.iuh.modules.hr.service.HrComparisonService;
import fit.iuh.modules.hr.service.HrStageEvaluationService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.UUID;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/hr")
public class HrCaseController {
    private final HrCaseRepository cases;
    private final HrCaseService reviews;
    private final HrComparisonService criteria;
    private final HrAiRunService aiRuns;
    private final HrStageEvaluationService stageEvaluations;

    @GetMapping("/cases")
    public Page queue(@RequestParam(defaultValue = "ALL") QueueFilter filter,
                      @RequestParam(defaultValue = "0") @Min(0) int page) { return cases.page(filter, page); }

    @GetMapping("/reviewers")
    public List<Reviewer> reviewers() { return cases.reviewers(); }

    @GetMapping("/cases/{id}")
    public Detail detail(@PathVariable UUID id) { return reviews.detail(id); }

    @GetMapping("/cases/{id}/ai-runs")
    public HrAiRunDtos.Page aiRuns(@PathVariable UUID id,
                                   @RequestParam(defaultValue = "ANALYSIS") HrAiRunDtos.Kind kind,
                                   @RequestParam(defaultValue = "0") @Min(0) int page) {
        return aiRuns.history(id, kind, page);
    }

    @GetMapping("/cases/{id}/ai-runs/{runId}")
    public HrAiRunDtos.Result aiRun(@PathVariable UUID id, @PathVariable UUID runId,
                                   @RequestParam(defaultValue = "ANALYSIS") HrAiRunDtos.Kind kind) {
        return aiRuns.result(id, runId, kind);
    }

    @GetMapping("/cases/{id}/stage-evaluations")
    public List<HrStageEvaluationDtos.EvaluationItem> stageEvaluations(@PathVariable UUID id) {
        return stageEvaluations.list(id);
    }

    @PutMapping("/cases/{id}/stage-evaluations")
    public List<HrStageEvaluationDtos.EvaluationItem> saveStageEvaluation(
            @PathVariable UUID id,
            @Valid @RequestBody HrStageEvaluationDtos.SaveEvaluationInput input,
            @AuthenticationPrincipal User actor) {
        return stageEvaluations.save(id, input, actor.getId());
    }

    @PutMapping("/cases/{id}/findings")
    public Detail finding(@PathVariable UUID id, @Valid @RequestBody FindingInput input,
                          @AuthenticationPrincipal User actor) { return reviews.finding(id, input, actor.getId()); }

    @PutMapping("/cases/{id}/assignment")
    public Detail assignment(@PathVariable UUID id, @RequestBody Assignment input,
                             @AuthenticationPrincipal User actor) { return reviews.assign(id, input, actor.getId()); }

    @PutMapping("/cases/{id}/decision")
    public Detail decision(@PathVariable UUID id, @Valid @RequestBody DecisionInput input,
                           @AuthenticationPrincipal User actor) { return reviews.decide(id, input, actor.getId()); }

    @GetMapping("/cases/{id}/criteria")
    public Comparison criteria(@PathVariable UUID id) { return criteria.view(id, null); }

    @PutMapping("/cases/{id}/criteria")
    public Comparison save(@PathVariable UUID id, @Valid @RequestBody SaveRules input) { return criteria.save(id, input); }

    @PostMapping("/cases/{id}/comparison")
    public Comparison compare(@PathVariable UUID id, @Valid @RequestBody Rules input) { return criteria.view(id, input.rules()); }
}
