"""Adaptive decisions with a locked 3-tier calibrated V1 rubric and a scripted judge."""
from copy import deepcopy

import pytest

from adaptive_questioning.evidence.assessment import next_action
from adaptive_questioning.evidence.errors import ProviderUnavailableError, QuestionUnavailableError
from adaptive_questioning.evidence.models import (
    Action, Assessment, InterviewConfig, Mode, NextQuestionRequest, StartRequest, TransitionRequest,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.routing import gap_action, plan_turn
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_calibrated_blueprint import Provider, builder, java
from test_calibrated_interview import new_state, observe, start
from test_evidence_workflow import answer


def failed(cause):
    provider = Provider()
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    provider.gap_cause = cause
    return provider


def defer(engine, snapshot):
    result = engine.respond(TransitionRequest(
        snapshot=snapshot,
        turn_id=snapshot.pending_turn.turn_id,
        expected_state_version=snapshot.state_version,
        candidate_response="Thao tác này luôn nguyên tử.",
        defer_question=True,
    ))
    return NextQuestionRequest.model_validate(dict(
        snapshot=result.snapshot.model_dump(mode="json"),
        expected_state_version=result.snapshot.state_version,
    ))


@pytest.mark.parametrize("cause,action,pair", [
    ("CONSTRAINTS", Action.SIMPLIFY, (3, 2)),
    ("BOTH", Action.SIMPLIFY, (3, 2)),
    ("PREREQUISITE", Action.EASIER, (2, 3)),
    ("MISSING_DETAIL", Action.CLARIFY, (3, 3)),
    (None, Action.CLARIFY, (3, 3)),
    ("UNCERTAIN", Action.CLARIFY, (3, 3)),
])
@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_gap_selects_only_the_authorized_axis(cause, action, pair, channel):
    engine, first = start(failed(cause), channel=channel)
    assert not first.public.report.objectives[0].criteria[0].at_target
    request = defer(engine, first.snapshot)
    plan = request.snapshot.next_question_plan
    assert (plan.action, plan.depth, plan.difficulty) == (action, *pair)
    assert len(request.snapshot.turns) == 1


def test_both_diagnostics_have_separate_budgets_and_return_to_target():
    provider = failed("BOTH")
    engine, first = start(provider)
    request = defer(engine, first.snapshot)
    second = engine.next_question(request).snapshot
    third_request = defer(engine, second)
    third = engine.next_question(third_request).snapshot
    assert third.pending_turn.action == Action.EASIER
    state = third.objectives[third.queue[0]]
    progress, = state.criterion_progress.values()
    assert progress.simplified and not progress.lowered_depth
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    fourth = engine.next_question(defer(engine, third)).snapshot
    assert fourth.pending_turn.evidence_role == "TARGET"
    assert (fourth.pending_turn.question_depth, fourth.pending_turn.question_difficulty) == (3, 3)
    result = answer(engine, fourth, "Hai luồng cùng đọc trước khi ghi nên một cập nhật bị mất.")
    assert result.public.report.objectives[0].criteria[0].at_target
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert result.public.report.target_seniority == "SENIOR"
    assert [t.question_difficulty for t in result.public.turns] == [3, 2, 3, 3]


def test_prefer_constant_d_and_do_not_infer_a_gap_without_quote():
    state = new_state()
    variants = state.objective.criteria[0].variants
    variants.extend([variants[1].model_copy(update=dict(depth=2, difficulty=d, variant_id=str(d))) for d in (3, 5)])
    turn = observe(state, "target", "A", "fail")
    turn.judgment.gap_cause = "PREREQUISITE"
    assert next_action(state, turn) == Action.EASIER
    plan = plan_turn(state, Action.EASIER, key=state.active_criterion_id, mode=turn.mode, prior=turn)
    assert (plan.depth, plan.difficulty) == (2, 5)
    assert gap_action(state, turn, Mode.BEHAVIORAL) is None
    turn.judgment.observations[0].response_excerpt = ""
    assert gap_action(state, turn, turn.mode) == Action.CLARIFY


def test_exhausted_diagnostics_and_criterion_budget_do_not_loop():
    state = new_state()
    failed_turn = observe(state, "target", "A", "fail")
    failed_turn.judgment.gap_cause = "PREREQUISITE"
    assert next_action(state, failed_turn) is None
    for index in range(1, 6):
        turn = observe(state, "target", str(index), "fail")
    progress, = state.criterion_progress.values()
    assert progress.stop_reason == "CRITERION_BUDGET" and next_action(state, turn) is None


@pytest.mark.parametrize("depth_extension,expected", [(4, Action.DEEPER), (None, Action.INCREASE)])
def test_extension_direction_is_deterministic_and_limited(depth_extension, expected):
    state = new_state()
    obj = state.objective
    rows = [row.model_copy(update={"difficulty": row.difficulty - 1}) for row in obj.criteria[0].variants]
    rows.insert(0, rows[-1].model_copy(update=dict(depth=3, difficulty=5, variant_id="harder")))
    criterion = obj.criteria[0].model_copy(update={"variants": rows})
    state.objective = obj.model_copy(update={
        "target_difficulty": 4,
        "extension_depth": depth_extension,
        "criteria": [criterion],
    })
    turn = observe(state, "target", "A", "pass")
    assert next_action(state, turn, InterviewPolicy(allow_extension_probes=False)) is None
    assert next_action(state, turn) == expected
    plan = plan_turn(state, expected, key=state.active_criterion_id, mode=turn.mode, prior=turn)
    assert (plan.depth, plan.difficulty) == ((4, 4) if depth_extension else (3, 5))
    extension = observe(state, plan.variant_id, "B", "fail", action=expected)
    assert next_action(state, extension) is None and state.assessment == Assessment.AT


@pytest.mark.parametrize("limit", ["max_questions", "max_questions_per_objective"])
def test_session_limits_precede_probe_generation(limit):
    provider = failed("BOTH")
    engine, first = start(provider)
    setattr(first.snapshot.config, limit, 1)
    result = answer(engine, first.snapshot, "Thao tác này luôn nguyên tử.")
    assert result.snapshot.is_finished and provider.question_number == 1
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


def test_stale_prewarm_is_discarded_without_charging_a_turn():
    engine, first = start(failed("CONSTRAINTS"))
    request = defer(engine, first.snapshot)
    snap = request.snapshot
    engine._schedule_next_prewarm(snap)
    engine._prewarmed_next[(snap.session_id, snap.state_version)].future.result(timeout=10)
    state = snap.objectives[snap.queue[0]]
    state.probe_reason = "Updated plan"
    snap.next_question_plan = snap.next_question_plan.model_copy(update={"reason": state.probe_reason})
    assert engine._consume_prewarmed_next(snap) == (None, None)
    assert state.turns_spent == 1 and len(snap.turns) == 1


def test_practice_after_prior_gap_starts_lower_and_requires_target_transfer():
    blueprint = builder("Senior").build([java()])
    key = blueprint.objectives[0].criteria[0].criterion_id
    engine = EvidenceWorkflow(Provider())
    snapshot = engine.start(StartRequest(
        session_id="practice",
        skills=[java()],
        blueprint=blueprint,
        prior_attempts={"criterion_assessments": {key: "DEMONSTRATED_BELOW_TARGET"}},
        config=InterviewConfig(session_purpose="PRACTICE", max_questions=2),
    )).snapshot
    assert snapshot.pending_turn.evidence_role == "DIAGNOSTIC"
    follow = answer(engine, snapshot, "Hai luồng ghi đè lên nhau.").snapshot
    assert follow.pending_turn.evidence_role == "TARGET"
    assert follow.objectives[follow.queue[0]].assessment == Assessment.INSUFFICIENT


@pytest.mark.parametrize("failure", ["outage", "empty_checks", "invalid_review", "wrong_depth"])
def test_recheck_never_spends_a_turn_on_an_unmeasured_reserve(failure, monkeypatch):
    blueprint = builder("Senior").build([java()])
    obj, = blueprint.objectives
    provider = Provider()
    engine = EvidenceWorkflow(provider)
    request = StartRequest(
        session_id="recheck-reserve", skills=[java()], blueprint=blueprint, blueprint_revision=2,
        recheck_target=dict(objective_id=obj.objective_id, criterion_id=obj.criteria[0].criterion_id,
                            rubric_fingerprint="original", source_session_id="source"),
        config=InterviewConfig(max_questions=3, duration_seconds=300, recheck={"taskId": 1, "checklistItemId": 2}),
    )
    review = provider.review_question

    def invalid_draft(_):
        raise ValueError("invalid draft")

    def unavailable_or_rejected(context):
        if failure == "outage":
            raise ProviderUnavailableError("offline", status=503)
        if failure == "invalid_review":
            raise ValueError("review not parseable")
        changes = {"required_checks": []} if failure == "empty_checks" else {"observed_depth": 1}
        return review(context).model_copy(update=changes)

    monkeypatch.setattr(provider, "question", invalid_draft)
    monkeypatch.setattr(provider, "review_question", unavailable_or_rejected)
    with pytest.raises(QuestionUnavailableError):
        engine.start(request)
    monkeypatch.setattr(provider, "review_question", review)
    restored = engine.start(request).snapshot
    assert not restored.turns
    assert restored.pending_turn.observed_difficulty == obj.target_difficulty
    assert not restored.pending_turn.local_reserve
    assert restored.pending_turn.evidence_requirements


def test_recheck_verifies_recovery_at_original_target():
    blueprint = builder("Senior").build([java()])
    obj, = blueprint.objectives
    key = obj.criteria[0].criterion_id
    provider = failed("CONSTRAINTS")
    engine = EvidenceWorkflow(provider)
    snapshot = engine.start(StartRequest(
        session_id="recheck",
        skills=[java()],
        blueprint=blueprint,
        blueprint_revision=2,
        recheck_target=dict(
            objective_id=obj.objective_id,
            criterion_id=key,
            rubric_fingerprint="original",
            source_session_id="source",
        ),
        config=InterviewConfig(
            max_questions=3,
            duration_seconds=300,
            recheck={"taskId": 1, "checklistItemId": 2},
        ),
    )).snapshot
    second = engine.next_question(defer(engine, snapshot)).snapshot
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    third = engine.next_question(defer(engine, second)).snapshot
    assert third.pending_turn.question.criterion_ids == [key] and third.pending_turn.question_difficulty == 3
    assert third.pending_turn.action == Action.FOLLOW_UP


def test_budget_reserves_all_remaining_required_objectives():
    engine, initial = start(Provider(), questions=3)
    snap = initial.snapshot
    state = snap.objectives[snap.queue[0]]
    for key in ["B", "C"]:
        spare = deepcopy(state)
        spare.objective.objective_id = key
        spare.excluded_reason = "PLAN_BUDGET"
        snap.objectives[key] = spare
    snap.turns.append(snap.pending_turn)
    assert engine._should_skip_extension(snap, state, [state.active_criterion_id])


def test_too_little_time_for_an_extension_keeps_target_decision():
    engine, initial = start(Provider())
    snap = initial.snapshot
    state = snap.objectives[snap.queue[0]]
    snap.paused_remaining_seconds = state.objective.estimated_seconds - 1
    assert engine._should_skip_extension(snap, state, [state.active_criterion_id])
    snap.paused_remaining_seconds = state.objective.estimated_seconds
    assert not engine._should_skip_extension(snap, state, [state.active_criterion_id])


def test_expired_question_cannot_produce_a_failure_or_run_the_judge():
    from datetime import timedelta
    provider = failed("CONSTRAINTS")
    engine, first = start(provider)
    snap = first.snapshot
    result = engine.respond(TransitionRequest(
        snapshot=snap,
        turn_id=snap.pending_turn.turn_id,
        expected_state_version=snap.state_version,
        candidate_response="Câu trả lời muộn",
        received_at=snap.deadline_at + timedelta(seconds=1),
    ))
    assert result.snapshot.termination_reason == "TIME_BUDGET" and not result.snapshot.turns
    assert result.public.report.objectives[0].assessment == Assessment.NOT_ASSESSED


def test_frozen_policy_and_valid_prewarm_survive_a_change_of_workflow_defaults():
    engine, first = start(failed("CONSTRAINTS"))
    request = defer(engine, first.snapshot)
    engine._schedule_next_prewarm(request.snapshot)
    engine.policy = InterviewPolicy(allow_extension_probes=False, min_failure_contexts=3)
    result = engine.next_question(request)
    assert result.snapshot.policy == first.snapshot.policy
    assert result.snapshot.pending_turn.question_difficulty == 2
    assert engine.provider.question_number == 2 and len(result.snapshot.turns) == 1


def test_no_duplicate_probe_after_diagnostic_clarification_with_remaining_budget():
    state = new_state()
    observe(state, "target", "A", "fail")
    observe(state, "given", "B", "fail")
    turn = observe(state, "given", "B", "fail", action=Action.CLARIFY)
    turn.judgment.gap_cause = "BOTH"
    assert next_action(state, turn) is None


def test_blind_benchmark_counts_ties_failures_and_keeps_labels_private():
    from adaptive_questioning.optimization.benchmark_calibration import blind, score
    cases = [dict(case=dict(id=str(i), depth=3, difficulty=i, comparison_group="java-1"),
                  calibration_version="v1", seniority="SENIOR",
                  questions=[dict(mode="DEBUGGING", text=f"Task {i}", depth=3, difficulty=i)])
             for i in range(1, 4)]
    cases.append(dict(case=dict(id="failure"), questions=[], generation_error=dict(stage="q1")))
    tasks, key = blind(cases, seed=7)
    assert all(set(task) == {"id", "question", "mode", "coding_spec", "history"} for task in tasks)
    ratings = [dict(id=task["id"], depth=3, difficulty=max(2, int(task["question"][-1])),
                    aligned=True, grounded=True) for task in tasks]
    result = score(key, ratings)
    assert result["legacy"]["failed_stages"] == 1 and result["legacy"]["depth_fit"] is None
    assert result["v1"]["depth_fit"] == 1 and result["v1"]["difficulty_fit"] == 2 / 3
    assert result["v1"]["correctly_ordered"] == 0.5
    with pytest.raises(ValueError):
        score(key, ratings + ratings[:1])


def test_benchmark_calibration_records_independent_axes_without_using_level_as_difficulty():
    from adaptive_questioning.optimization.benchmark_interview_quality import PilotCase, run_case
    case = PilotCase(
        id="java",
        role="Senior Java Developer",
        skill="Java",
        task="Phân tích lỗi khi sử dụng Java Collections.",
        cv="",
        level=2,
        depth=3,
        difficulty=3,
        expected="Chỉ ra nguyên nhân.",
        no_experience=False,
    )
    row = run_case(case, EvidenceWorkflow(Provider()), calibrated=True)
    assert "generation_error" not in row, row.get("generation_error")
    assert row["exact_target_difficulty"] and row["exact_target_depth"]
    assert row["questions"][0]["difficulty"] == 3 and row["questions"][0]["depth"] == 3
