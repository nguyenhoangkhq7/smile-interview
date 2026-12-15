"""Shared Java/Python outcome matrix and end-to-end calibrated V1 generation/assessment tests."""
from copy import deepcopy
import json

import dspy
import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.assessment import apply_judgment, assess
from adaptive_questioning.evidence.errors import QuestionUnavailableError
from adaptive_questioning.evidence.dspy_modules import ComplexityCheck, TaskReviewReading, build_judge_inputs
from adaptive_questioning.evidence.models import (
    Action, Assessment, InterviewConfig, Judgment, Mode, NextQuestionRequest, Objective, ObjectiveState,
    Observation, Snapshot, StartRequest, StoredQuestion, TransitionRequest, Turn, TurnClarification,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, encode_context
from adaptive_questioning.evidence.reporting import objective_report
from adaptive_questioning.evidence.requirements import requirement_scope
from adaptive_questioning.evidence.seniority import resolve_seniority
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR
from test_calibrated_blueprint import Provider, java
from test_depth_difficulty_baseline import FIXTURE
from test_evidence_workflow import answer

read_snapshot = Snapshot.model_validate


def _reading(depth=2, difficulty=2, **overrides):
    kind = {1: "EXPLAIN", 2: "APPLY", 3: "DIAGNOSE", 4: "DESIGN"}[depth]
    data = dict(
        response_kind=kind,
        depth_evidence="Đúng mức độ tư duy yêu cầu.",
        complexity=ComplexityCheck(
            multiple_interacting_rules=difficulty >= 2,
            coupled_states_or_conflict=difficulty >= 3,
        ),
        difficulty_evidence="Đúng mức độ phức tạp yêu cầu.",
        coherent=True,
        premise_check="Dữ kiện nhất quán và đủ để trả lời.",
        safety_verdict="ALIGNED",
        reason="",
        required_checks=["Chỉ ra nguyên nhân chính."],
    )
    data.update(overrides)
    return TaskReviewReading.model_validate(data)

MATRIX = json.loads(FIXTURE.with_name("calibrated_evidence.json").read_text(encoding="utf-8"))


def new_state():
    obj = json.loads(FIXTURE.with_name("calibrated_v1.json").read_text(encoding="utf-8"))["objectives"][0]
    obj["extension_depth"] = 4
    obj["criteria"][0]["variants"].append(MATRIX["extension"])
    return ObjectiveState(objective=Objective.model_validate(obj), selected_mode=Mode.DEBUGGING)


def observe(state, variant, scope, result, *, action=None, resolves=False, policy=None, observed_difficulty=None):
    criterion = state.objective.criteria[0]
    v = next(item for item in criterion.variants if item.variant_id == variant)
    failed, unknown = result == "fail", result == "unknown"
    text = "Không biết" if unknown else f"Câu trả lời về tình huống {scope}."
    if action is None:
        action = {"given": Action.SIMPLIFY, "deeper": Action.DEEPER}.get(
            variant, Action.FOLLOW_UP if state.turns_spent else Action.INITIAL)
    obs = Observation(
        criterion_id=criterion.criterion_id,
        response_excerpt="" if unknown else text,
        observation="NO_EVIDENCE" if unknown else "CONTRADICTS" if failed else "SUPPORTS",
        performance="UNDETERMINED" if unknown else "BELOW" if failed else "AT_TARGET",
        rationale="Đối chiếu với trình tự cập nhật.",
        resolves_contradiction=resolves,
    )
    turn = Turn(
        turn_id=f"t{state.turns_spent}",
        objective_id=state.objective.objective_id,
        skill_id="java",
        mode="DEBUGGING",
        action=action,
        answer=text,
        question_depth=v.depth,
        question_difficulty=v.difficulty,
        observed_difficulty=observed_difficulty,
        variant_id=variant,
        evidence_role=v.evidence_role,
        practice_step="RETRY" if result == "retry" else None,
        clarifications=[TurnClarification(kind="HINT", answer="Hãy xem lại log.")] if result == "hint" else [],
        question=StoredQuestion(
            text=f"Phân tích lỗi {scope}?",
            criterion_ids=[criterion.criterion_id],
            evidence_scope=scope,
        ),
        judgment=Judgment(
            observations=[obs],
            feedback="",
            explicit_inability=unknown,
            inability_excerpt=text if unknown else "",
        ),
    )
    apply_judgment(state, turn, policy or InterviewPolicy())
    return turn


def test_easier_extension_does_not_establish_above_target():
    state = new_state()
    target = next(v.variant_id for v in state.objective.criteria[0].variants if v.evidence_role == "TARGET")
    observe(state, target, "initial-diagnosis", "pass")
    assert state.assessment == Assessment.AT
    extension = observe(state, "deeper", "basic-design", "pass", observed_difficulty=1)
    assert not state.evidence_history[-1].independent
    assert state.assessment == Assessment.AT
    assert extension.evidence_role == "EXTENSION"


@pytest.mark.parametrize("sample", MATRIX["cases"], ids=lambda row: row["id"])
def test_shared_matrix(sample):
    state = new_state()
    for step in sample["steps"]:
        observe(state, *step)
    assert state.assessment.value == sample["expected"]
    report = objective_report(state)
    assert (report.target_depth, report.target_difficulty) == (3, 5)
    for row, original in zip(report.evidence, state.evidence_history, strict=True):
        assert row.depth_role == row.evidence_role == original.evidence_role
        assert row.independent == original.independent
        assert (row.question_depth, row.question_difficulty) == (original.question_depth, original.question_difficulty)
    assert all(item.evidence_role == "TARGET" for item in state.criterion_results.values())


def start(provider, *, channel="TEXT", questions=4, level="Senior", purpose="ASSESSMENT"):
    engine = EvidenceWorkflow(provider)
    req = StartRequest(
        session_id="new",
        skills=[java()],
        calibration_version="v1",
        seniority=resolve_seniority(level),
        config=InterviewConfig(
            interaction_mode=channel,
            max_questions=questions,
            session_purpose=purpose,
        ),
    )
    return engine, engine.start(req)


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
@pytest.mark.parametrize("defect", ["wrong_d", "wrong_l", "role", "id", "review_error", "wrong_skill", "review_depth", "rubric", "definition"])
def test_hard_defect_never_leaks_and_recovers_via_deterministic_fallback(channel, defect):
    provider = Provider()
    generate, review = provider.question, provider.review_question

    def bad_question(context):
        q = generate(context)
        changes = {
            "wrong_d": {"difficulty": 1},
            "wrong_l": {"depth": 1},
            "role": {"evidence_role": "EXTENSION"},
            "id": {"variant_id": "invented"},
            "definition": {"text": "Java Collections là gì?"},
        }
        return q.model_copy(update=changes.get(defect, {}))

    def bad_review(context):
        if defect == "review_error":
            return "ALIGNED"
        base = review(context)
        if defect == "review_depth":
            return base.model_copy(update={"observed_depth": 2})
        if defect in {"wrong_skill", "rubric"}:
            return base.model_copy(update={"verdict": "WRONG_SKILL" if defect == "wrong_skill" else "RUBRIC_MISMATCH"})
        return base

    provider.question, provider.review_question = bad_question, bad_review
    if defect in {"review_error", "wrong_skill", "review_depth", "rubric"}:
        with pytest.raises(QuestionUnavailableError):
            start(provider, channel=channel)
        assert provider.question_number == 2
        return
    _, res = start(provider, channel=channel)
    turn = read_snapshot(res.snapshot.model_dump()).pending_turn
    assert not turn.local_reserve
    assert turn.observed_difficulty == 3
    assert turn.evidence_requirements
    assert (turn.question_depth, turn.question_difficulty) == (3, 3)
    assert turn.question.text != "Java Collections là gì?"
    assert provider.question_number == 2


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
@pytest.mark.parametrize("defect,obs_l,obs_d", [
    ("easy", 3, 1),
])
def test_safe_axis_mismatch_selects_best_candidate_with_observed_tag(channel, defect, obs_l, obs_d):
    provider = Provider()
    review = provider.review_question

    def soft_review(context):
        overrides = {
            "easy": {"observed_difficulty": obs_d},
            "depth": {"observed_depth": obs_l},
            "rubric": {"verdict": "RUBRIC_MISMATCH"},
        }[defect]
        return review(context).model_copy(update=overrides)

    provider.review_question = soft_review
    _, res = start(provider, channel=channel)
    turn = read_snapshot(res.snapshot.model_dump()).pending_turn
    assert turn.local_reserve is False
    assert turn.observed_difficulty == obs_d
    assert turn.needs_target_check
    assert (turn.question_depth, turn.question_difficulty) == (3, 3)
    assert provider.question_number == 2


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_deferred_simplify_and_recovery_preserve_actual_pair(channel):
    provider = Provider()
    engine, first = start(provider, channel=channel, questions=3)
    pending = first.snapshot.pending_turn
    assert pending.evidence_role == "TARGET" and pending.question_difficulty == 3
    assert "variant_id" not in first.public.pending_turn.model_dump()
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    data = engine.respond(TransitionRequest(
        snapshot=first.snapshot,
        turn_id=pending.turn_id,
        expected_state_version=first.snapshot.state_version,
        candidate_response="Các thao tác này luôn nguyên tử.",
        defer_question=True,
    )).snapshot
    assert data.next_question_plan.action == Action.SIMPLIFY
    assert data.next_question_plan.difficulty == 2
    restored = NextQuestionRequest.model_validate(dict(snapshot=data.model_dump(), expected_state_version=data.state_version))
    second = engine.next_question(restored).snapshot
    assert second.pending_turn.question_depth == 3 and second.pending_turn.question_difficulty == 2
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    judged = []
    judge = provider.judge

    def capture(context):
        judged.append(json.loads(context))
        return judge(context)

    provider.judge = capture
    third = answer(engine, second, "Thao tác ghi sau đã ghi đè bản cập nhật trước.").snapshot
    assert third.pending_turn.question_difficulty == 3 and third.pending_turn.action == Action.FOLLOW_UP
    assert next(iter(third.objectives.values())).assessment == Assessment.BELOW
    raw = json.dumps(judged[0], ensure_ascii=False)
    assert "SENIOR" not in raw and "variants" not in raw
    fields = build_judge_inputs(raw)
    assert json.loads(fields["turn_context"])["question_difficulty"] == 2
    assert "difficulty_dimensions" not in json.loads(fields["turn_context"])
    assert "Never use another task as a source of credit" in judged[0]["scope_rule"]
    assert "design_standard" not in raw and "calibration_example" not in raw
    result = answer(engine, third, "Hai luồng cùng đọc trước khi ghi, nên một lần ghi bị mất.")
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert [e.question_difficulty for e in result.public.report.objectives[0].evidence] == [3, 2, 3]
    from adaptive_questioning.evidence.reporting import report

    diagnostic = result.snapshot.model_copy(deep=True)
    diagnostic.turns[1].observed_difficulty = 1
    review = report(diagnostic).turn_reviews[1]
    assert review.difficulty_unverified and "ước tính D1" in review.reason
    assert "theo kế hoạch L3-D2" in review.reason
    assert "difficulty_dimensions" not in result.public.model_dump_json()
    read_snapshot(result.snapshot.model_dump(mode="json"))


def test_contradiction_needs_independent_verification_and_minimum_contexts_are_frozen():
    state = new_state()
    observe(state, "target", "A", "pass")
    observe(state, "target", "B", "fail")
    observe(state, "target", "C", "pass", resolves=True)
    assert state.assessment == Assessment.INSUFFICIENT
    observe(state, "target", "C", "pass", action=Action.VERIFY, resolves=True)
    assert state.contradictions
    observe(state, "target", "D", "pass", action=Action.VERIFY, resolves=True)
    assert state.assessment == Assessment.AT
    state = new_state()
    observe(state, "target", "A", "fail")
    observe(state, "given", "B", "pass")
    assert assess(state, InterviewPolicy(min_failure_contexts=3)) == Assessment.INSUFFICIENT


def test_difficulty_only_extension_and_requirement_isolation():
    state = new_state()
    obj = state.objective
    new_variants = [
        obj.criteria[0].variants[index].model_copy(update=dict(depth=depth, difficulty=difficulty))
        for index, (depth, difficulty) in enumerate([(3, 4), (3, 3), (3, 5)])
    ]
    criterion = obj.criteria[0].model_copy(update={"variants": new_variants})
    state.objective = obj.model_copy(update={"extension_depth": None, "target_difficulty": 4, "criteria": [criterion]})
    turn = observe(state, "target", "A", "pass")
    extension = observe(state, "deeper", "B", "pass", action=Action.INCREASE)
    assert state.assessment == Assessment.ABOVE
    extension.question.evidence_scope = "A"
    assert requirement_scope(extension) != requirement_scope(turn)
    state.objective.criteria.append(state.objective.criteria[0].model_copy(update={"criterion_id": "java-c2"}))
    assert assess(state) == Assessment.INSUFFICIENT


def test_invalid_restored_plan_or_turn_rejected_before_model_call():
    engine, first = start(Provider())
    data = first.snapshot.model_dump()
    for field in ("variant_id", "question_difficulty", "evidence_role"):
        copy = deepcopy(data)
        del copy["pending_turn"][field]
        with pytest.raises(ValidationError):
            TransitionRequest(snapshot=copy, turn_id="fake", expected_state_version=1, candidate_response="x")
    data["calibration_version"] = "v2"
    with pytest.raises(ValidationError):
        read_snapshot(data)


@pytest.mark.parametrize("compiled", [False, True])
@pytest.mark.parametrize("mode", list(Mode))
@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_dspy_generation_and_review_keep_the_pair_for_every_mode(compiled, mode, channel):
    engine, first = start(Provider(), channel=channel)
    snapshot = first.snapshot
    state = snapshot.objectives[snapshot.queue[0]]
    state.selected_mode = mode
    state.objective.suitable_modes[0].mode = mode
    context = engine._question_context(snapshot, Action.INITIAL)
    contract = context["required_question_contract"]
    q = {k: contract[k] for k in ("criterion_ids", "depth", "difficulty", "mode", "evidence_role", "variant_id")}
    q.update(text="Vì sao hai luồng cùng tăng bộ đếm mà kết quả chỉ tăng một lần?", evidence_scope="counter")
    verbal = mode not in {Mode.CODING, Mode.BEHAVIORAL}
    outputs = [
        {"question": {k: q[k] for k in ("text", "evidence_scope")}},
        {"review": _reading(3, 3, required_checks=["Chỉ ra lần ghi đè."]).model_dump()},
    ]
    lm = dspy.utils.DummyLM(outputs)
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR) if compiled else None)
    draft = provider.question(encode_context(context))
    assert all(getattr(draft, k) == v for k, v in q.items())
    assert EvidenceWorkflow(provider)._review_calibrated_question(context, draft)[0] == "ALIGNED"
    assert draft._rubric_checks == ["Chỉ ra lần ghi đè."]
    # Exactly 2 LLM calls total: 1 generation + 1 unified blind review!
    assert len(lm.history) == 2
    for index, call in enumerate(lm.history):
        body = json.dumps(call["messages"], ensure_ascii=False)
        if index == 1:
            assert "variant_contract" not in body and "variant_id" not in body and "target_depth" not in body
            assert q["text"] in body
        elif index == 0:
            if verbal:
                assert "VerbalDraft" in body and "hidden_tests" not in body
            assert channel in body and mode.value in body


def test_clarification_of_simplified_task_remains_diagnostic_with_same_checks():
    provider = Provider()
    engine, first = start(provider, questions=3)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    second = answer(engine, first.snapshot, "Thao tác này không thể bị ghi đè.").snapshot
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.question

    def clarify(context):
        q = original(context)
        q.text = "Trong lịch đã cho, lần ghi sau dùng giá trị nào?"
        return q

    provider.question = clarify
    third = answer(engine, second, "Có một cập nhật bị thiếu.").snapshot
    turn = third.pending_turn
    assert turn.action == Action.CLARIFY and turn.evidence_role == "DIAGNOSTIC"
    assert turn.question_difficulty == 2 and turn.variant_id == second.pending_turn.variant_id
    assert turn.evidence_requirements == second.pending_turn.evidence_requirements
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    final = answer(engine, third, "Lần ghi sau dùng giá trị 0 ban đầu.")
    assert final.public.report.objectives[0].assessment not in {Assessment.AT, Assessment.ABOVE}


def test_practice_retry_is_assisted_and_transfer_needs_an_independent_case():
    provider = Provider()
    engine, first = start(provider, purpose="PRACTICE", questions=3)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    retry = answer(engine, first.snapshot, "Thao tác này luôn nguyên tử.").snapshot
    assert retry.pending_turn.practice_step == "RETRY"
    assert retry.pending_turn.question == first.snapshot.pending_turn.question
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    original = provider.question

    def transfer_question(context):
        return original(context).model_copy(update={"text": "Vì sao giỏ hàng thiếu sản phẩm khi hai yêu cầu ghi đồng thời?"})

    provider.question = transfer_question
    transfer = answer(engine, retry, "Một lần ghi đè lần ghi trước.").snapshot
    assert transfer.pending_turn.practice_step == "TRANSFER"
    assert not transfer.objectives[transfer.queue[0]].evidence_history[-1].independent
    final = answer(engine, transfer, "Hai luồng đọc cùng dữ liệu cũ nên mất cập nhật.")
    assert final.public.report.objectives[0].assessment == Assessment.AT


def test_followup_with_off_axis_review_delivers_best_candidate_without_crashing():
    provider = Provider()
    engine, first = start(provider)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    original = provider.review_question
    provider.review_question = lambda ctx: original(ctx).model_copy(update={"observed_difficulty": 3})
    res = answer(engine, first.snapshot, "Không thể ghi đè.")
    turn = read_snapshot(res.snapshot.model_dump()).pending_turn
    assert turn.action == Action.SIMPLIFY
    assert turn.question_difficulty == 2
    assert turn.observed_difficulty == 3
    assert not turn.local_reserve


def test_invalid_scope_or_answer_cannot_be_restored():
    engine, first = start(Provider(), questions=1)
    result = answer(engine, first.snapshot, "Hai lần ghi dùng cùng dữ liệu cũ.")
    data = result.snapshot.model_dump()
    data["turns"][0]["answer"] = "Nội dung đã thay đổi"
    with pytest.raises(ValidationError):
        read_snapshot(data)


def test_secondary_observations_are_stripped_in_calibrated_v1():
    state = new_state()
    secondary = state.objective.criteria[0].model_copy(deep=True, update={"criterion_id": "java-c2"})
    state.objective.criteria.append(secondary)
    state.objective.suitable_modes[0].criterion_indices.append(1)
    turn = observe(new_state(), "target", "A", "pass")
    primary = "Cả hai luồng đã cùng đọc giá trị trước khi ghi."
    other = "Giá trị thứ hai được ghi sau nên thay thế hoàn toàn giá trị trước đó."
    turn.answer = f"{primary} {other}"
    turn.judgment.observations[0].response_excerpt = primary
    turn.judgment.secondary_observations = [Observation(
        criterion_id="java-c2",
        response_excerpt=other,
        performance="AT_TARGET",
        observation="SUPPORTS",
        rationale="Xác định được lần ghi đè dữ liệu.",
    )]
    apply_judgment(state, turn)
    assert "java-c2" not in state.criterion_results
    assert turn.judgment.secondary_observations == []
    assert all((e.question_depth, e.question_difficulty) == (turn.question_depth, turn.question_difficulty)
               for e in state.evidence_history)


def test_tampered_deferred_plan_cannot_be_used_after_restore():
    provider = Provider()
    engine, initial = start(provider)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    result = engine.respond(TransitionRequest(
        snapshot=initial.snapshot,
        turn_id=initial.snapshot.pending_turn.turn_id,
        expected_state_version=initial.snapshot.state_version,
        candidate_response="Hai thao tác này luôn nguyên tử.",
        defer_question=True,
    ))
    for change in ({"difficulty": 3}, {"depth": 2}, {"action": "FOLLOW_UP"}, {"variant_id": "target"}):
        payload = result.snapshot.model_dump()
        payload["next_question_plan"].update(change)
        with pytest.raises(ValidationError):
            NextQuestionRequest(snapshot=payload, expected_state_version=payload["state_version"])


def test_duplicate_answer_in_clarification_counts_once_for_failure_but_keeps_both_observations():
    state = new_state()
    observe(state, "target", "A", "fail")
    observe(state, "target", "A", "fail", action=Action.CLARIFY)
    assert len(state.evidence_history) == 2
    assert state.assessment == Assessment.INSUFFICIENT
    assert state.criterion_results["java-c1"].turn_id == "t1"


def test_diagnostic_with_less_depth_does_not_meet_target_even_at_same_difficulty():
    state = new_state()
    variants = list(state.objective.criteria[0].variants)
    variants[1] = variants[1].model_copy(update=dict(depth=2, difficulty=5))
    state.objective.criteria[0].variants = variants
    turn = observe(state, "given", "A", "pass", action=Action.EASIER)
    assert turn.question_depth == 2 and turn.question_difficulty == 5
    assert state.assessment == Assessment.INSUFFICIENT and not state.criterion_results


@pytest.mark.parametrize("invalid", [
    "beyond_target", "wrong_role", "diagnostic_at_target", "wrong_action", "wrong_objective", "admission_with_pass",
])
def test_impossible_pairs_cannot_enter_evidence_history(invalid):
    state = new_state()
    turn = observe(new_state(), "given", "A", "pass")
    if invalid == "beyond_target":
        turn.question_depth = 4
    elif invalid == "wrong_role":
        turn.evidence_role = "TARGET"
    elif invalid == "wrong_action":
        turn.action = Action.VERIFY
    elif invalid == "wrong_objective":
        turn.objective_id = "different"
    elif invalid == "admission_with_pass":
        turn.judgment.explicit_inability = True
        turn.judgment.inability_excerpt = turn.answer
    else:
        turn.question_difficulty = 5
    before = state.model_dump()
    with pytest.raises(ValueError):
        apply_judgment(state, turn)
    assert state.model_dump() == before


def test_disabled_extension_cannot_consume_budget_or_change_assessment():
    state = new_state()
    observe(state, "target", "A", "pass")
    assert state.assessment == Assessment.AT
    assert assess(state, InterviewPolicy(allow_extension_probes=False)) == Assessment.AT
