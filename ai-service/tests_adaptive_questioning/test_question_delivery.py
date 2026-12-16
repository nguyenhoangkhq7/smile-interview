"""0%-failure delivery, Best-of-2 selection, and psychometric integrity tests for calibrated V1."""
from itertools import product
import json

import pytest

from adaptive_questioning.evidence.difficulty import (
    deterministic_profile,
    deterministic_variants,
    feasible_difficulty,
)
from adaptive_questioning.evidence.errors import ProviderUnavailableError, QuestionUnavailableError
from adaptive_questioning.evidence.models import (
    Action, Assessment, InterviewConfig, Mode, Snapshot, StartRequest, TransitionRequest,
)
from adaptive_questioning.evidence.planning import requirements_for
from adaptive_questioning.evidence.question_reserve import deterministic_fallback_question
from adaptive_questioning.evidence.seniority import resolve_seniority
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from local_code_runner import LocalSubprocessCodeRunner
from test_calibrated_blueprint import Provider
from test_calibrated_interview import start
from test_evidence_workflow import answer, skill_with_task

read_snapshot = Snapshot.model_validate


FEASIBLE_CELLS = sorted({
    (depth, feasible_difficulty(depth, difficulty))
    for depth, difficulty in product(range(1, 5), range(1, 4))
})


class UnavailableProvider(Provider):
    def __init__(self):
        super().__init__()
        self.q_calls = 0

    def question(self, context):
        self.q_calls += 1
        raise ProviderUnavailableError("offline", status=503)


def _request_for(depth: int, difficulty: int, *, mode: Mode, channel: str, skill_id: str = "java") -> StartRequest:
    task = f"Thực hiện tác vụ {skill_id} ở mức L{depth} D{difficulty}."
    anchor = f"Chứng minh năng lực {skill_id} ở mức L{depth}."
    above = f"Mở rộng phân tích đánh đổi cho {skill_id}."
    ext = min(4, depth + 1) if depth < 4 else 4
    variants = [v.model_dump(mode="json") for v in deterministic_variants(
        depth=depth, difficulty=difficulty, extension_depth=ext,
        task_features="Dữ kiện mục tiêu", at_target=anchor, above_target=above, allow_extension=True,
    )]
    profile = deterministic_profile(task, difficulty).model_dump(mode="json")
    skill_input = skill_with_task(skill_id, task)
    req_id = next(iter(requirements_for([skill_input])))
    bp = {
        "calibration_version": "v1",
        "seniority": resolve_seniority({1: "Intern", 2: "Junior", 3: "Senior"}[difficulty]).model_dump(mode="json"),
        "objectives": [{
            "requirement_id": req_id,
            "skill_id": skill_id,
            "objective_id": f"{skill_id}-L{depth}-D{difficulty}",
            "claim": task,
            "target_depth": depth,
            "target_difficulty": difficulty,
            "extension_depth": ext,
            "depth_basis": "TASK_INTERPRETATION",
            "depth_rationale": "Theo JD.",
            "depth_evidence_spans": [task],
            "difficulty_basis": "ROLE_SENIORITY",
            "difficulty_rationale": "Theo cấp bậc.",
            "difficulty_profile": profile,
            "criteria": [{
                "criterion_id": f"{skill_id}-c1",
                "expected_evidence": anchor,
                "below_target": "Chưa đạt chuẩn.",
                "at_target": anchor,
                "above_target": above,
                "variants": variants,
            }],
            "suitable_modes": [{"mode": mode.value, "criterion_indices": [0]}],
            "requirement_kind": "REQUIRED",
            "jd_evidence_spans": [task],
            "estimated_seconds": 150,
        }],
    }
    return StartRequest(
        session_id=f"s-{skill_id}-L{depth}-D{difficulty}-{channel}",
        skills=[skill_input],
        blueprint=bp,
        calibration_version="v1",
        seniority=bp["seniority"],
        config=InterviewConfig(interaction_mode=channel, max_questions=3),
    )


@pytest.mark.parametrize("depth,difficulty", FEASIBLE_CELLS)
@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_all_eleven_feasible_cells_survive_outage_with_zero_failure(depth, difficulty, channel):
    mode = {1: Mode.TECHNICAL_EXPLANATION, 2: Mode.TECHNICAL_EXPLANATION, 3: Mode.DEBUGGING, 4: Mode.DESIGN}[depth]
    provider = UnavailableProvider()
    engine = EvidenceWorkflow(provider, code_runner=LocalSubprocessCodeRunner())
    result = engine.start(_request_for(depth, difficulty, mode=mode, channel=channel, skill_id="kubernetes"))
    turn = read_snapshot(result.snapshot.model_dump()).pending_turn
    assert provider.q_calls == 1
    assert turn.local_reserve is True and turn.observed_difficulty is None
    assert (turn.question_depth, turn.question_difficulty, turn.mode) == (depth, difficulty, mode)
    assert turn.evidence_role == "TARGET" and turn.variant_id == "target"
    assert "kubernetes" in result.public.pending_turn.question.casefold()
    assert "Chứng minh năng lực" not in result.public.pending_turn.question
    if channel == "VOICE":
        assert len(turn.question.text.split()) <= 90 and not turn.question.requires_code
    assert "local_reserve" not in result.public.model_dump_json()


def test_repeated_unmeasured_retry_yields_to_an_unasked_objective():
    engine = EvidenceWorkflow(UnavailableProvider())
    first = engine.start(StartRequest(
        session_id="reserve-retry",
        skills=[skill_with_task("java", "Explain Java inheritance"),
                skill_with_task("postgresql", "Explain PostgreSQL transactions")],
        config=InterviewConfig(interaction_mode="TEXT", max_questions=5),
    )).snapshot
    assert first.pending_turn.local_reserve and len(first.queue) > 1
    following = answer(engine, first).snapshot
    assert following.pending_turn.objective_id != first.pending_turn.objective_id
    assert following.turns[0].local_reserve and not following.turns[0].calibration_verified
    read_snapshot(following.model_dump())


@pytest.mark.parametrize("language", ["python", "javascript", "sql"])
@pytest.mark.parametrize("difficulty", [1, 2, 3])
def test_local_coding_fallback_passes_real_reference_runner(language, difficulty):
    engine = EvidenceWorkflow(UnavailableProvider(), code_runner=LocalSubprocessCodeRunner())
    req = _request_for(2, difficulty, mode=Mode.CODING, channel="TEXT", skill_id=language)
    turn = engine.start(req).snapshot.pending_turn
    assert turn.local_reserve is True
    assert turn.question.coding_spec is not None
    assert turn.question.coding_spec.language == language
    assert turn.question.coding_spec.reference_solution not in json.dumps(turn.question.coding_spec.to_public().model_dump())


def test_unavailable_compiled_language_delivers_non_sandbox_coding_with_zero_failure(monkeypatch):
    monkeypatch.delenv("CODE_RUNNER_COMPILED", raising=False)
    engine = EvidenceWorkflow(UnavailableProvider(), code_runner=LocalSubprocessCodeRunner())
    req = _request_for(2, 3, mode=Mode.CODING, channel="TEXT", skill_id="java")
    turn = read_snapshot(engine.start(req).snapshot.model_dump()).pending_turn
    assert turn.mode == Mode.CODING
    assert turn.question.coding_spec is None
    assert turn.local_reserve is True


@pytest.mark.parametrize("failure", ["bad_json", "review_outage", "wrong_skill", "gives_solution"])
def test_hard_failures_never_leak_rejected_draft_and_fall_back_safely(failure):
    provider = Provider()
    calls = []

    def question(raw):
        calls.append(json.loads(raw))
        if failure == "bad_json":
            raise ValueError("bad json")
        result = Provider.question(provider, raw)
        result.text = f"Theo yêu cầu JD về Java: Bản nháp lỗi {len(calls)}. Set hoạt động ra sao?"
        return result

    def review(raw):
        if failure == "review_outage":
            raise ProviderUnavailableError("offline", status=429)
        verdict = "WRONG_SKILL" if failure == "wrong_skill" else "GIVES_SOLUTION"
        return Provider.review_question(provider, raw).model_copy(update={"verdict": verdict})

    provider.question, provider.review_question = question, review
    engine = EvidenceWorkflow(provider)
    request = _request_for(1, 2, mode=Mode.TECHNICAL_EXPLANATION, channel="TEXT")
    if failure == "review_outage":
        turn = engine.start(request).snapshot.pending_turn
        assert turn.local_reserve and "Bản nháp lỗi" not in turn.question.text
        assert len(calls) == 1
    else:
        with pytest.raises(QuestionUnavailableError):
            engine.start(request)
        assert len(calls) == 2


def test_best_of_two_selects_lower_loss_candidate_and_preserves_psychometric_guard():
    provider = Provider()
    drafts = iter([
        "Theo yêu cầu JD về Java: Câu một quá dễ chỉ hỏi khái niệm cơ bản?",
        "Theo yêu cầu JD về Java: Câu hai gần mục tiêu với hai quy tắc ràng buộc?",
    ])
    reviews = iter([
        {"observed_depth": 1, "observed_difficulty": 1},  # loss = 10*2 + 3*2 = 26
        {"observed_depth": 3, "observed_difficulty": 2},  # loss = 10*0 + 3*1 = 3
    ])
    base_q, base_r = provider.question, provider.review_question
    provider.question = lambda raw: base_q(raw).model_copy(update={"text": next(drafts)})
    provider.review_question = lambda raw: base_r(raw).model_copy(update=next(reviews))

    engine, initial = start(provider)
    turn = read_snapshot(initial.snapshot.model_dump()).pending_turn
    assert "Câu hai gần mục tiêu" in turn.question.text
    assert turn.observed_difficulty == 2
    assert turn.needs_target_check is True
    assert not turn.local_reserve

    # Passing an easier-than-target opening (observed D2 < target D3) MUST NOT falsely certify AT_TARGET.
    response = engine.respond(TransitionRequest(
        snapshot=initial.snapshot,
        turn_id=turn.turn_id,
        expected_state_version=initial.snapshot.state_version,
        candidate_response="Hai luồng cùng đọc giá trị cũ rồi ghi đè lên nhau.",
        defer_question=True,
    ))
    restored = read_snapshot(response.snapshot.model_dump())
    state = restored.objectives[restored.turns[0].objective_id]
    assert state.assessment == Assessment.INSUFFICIENT
    assert not state.criterion_results
    assert not state.evidence_history[0].independent
    assert restored.next_question_action == Action.FOLLOW_UP


def test_local_fallback_at_question_limit_is_inconclusive_and_cannot_invent_measurement():
    provider = UnavailableProvider()
    engine = EvidenceWorkflow(provider)
    req = _request_for(1, 1, mode=Mode.TECHNICAL_EXPLANATION, channel="TEXT")
    req.config.max_questions = 1
    result = answer(engine, engine.start(req).snapshot, "Mã trùng không được thêm lần nữa.")
    assert result.snapshot.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert "chưa được đo" in result.public.report.turn_reviews[0].reason
    data = result.snapshot.model_dump()
    data["turns"][0]["observed_difficulty"] = 1
    with pytest.raises(ValueError, match="no reviewer measurement"):
        read_snapshot(data)


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_outage_uses_public_skill_name_instead_of_internal_id(channel):
    request = _request_for(2, 2, mode=Mode.TECHNICAL_EXPLANATION, channel=channel, skill_id="skill_004")
    request.skills[0].jd_skill_name = "Redis"
    result = EvidenceWorkflow(UnavailableProvider()).start(request)
    assert "Redis" in result.public.pending_turn.question
    assert "004" not in result.public.pending_turn.question


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
@pytest.mark.parametrize("claim", ["", "Dùng SET NX EX để khóa Redis."])
def test_fallback_keeps_private_solution_out_of_question(channel, claim):
    engine, initial = start(Provider())
    ctx = engine._question_context(initial.snapshot, Action.INITIAL)
    ctx.update(interaction_mode=channel, verification_context={"jd_excerpt": "Quản lý khóa Redis."})
    ctx["objective"].update(skill_id="redis", claim=claim)
    ctx["objective"]["criteria"][0].update(
        at_target="Dùng SET NX EX để khóa Redis.", expected_evidence="Kiểm tra token trước khi mở khóa.",
    )
    question = deterministic_fallback_question(ctx)
    assert "redis" in question.text.casefold()
    assert "SET NX EX" not in question.text and "token" not in question.text


def test_deterministic_fallback_avoids_repeating_prior_seen_text():
    engine, initial = start(Provider())
    ctx = engine._question_context(initial.snapshot, Action.INITIAL)
    first = deterministic_fallback_question(ctx)
    second = deterministic_fallback_question(ctx, prior_seen={" ".join(first.text.casefold().split())})
    assert first.text != second.text
    assert first._local_reserve and second._local_reserve
