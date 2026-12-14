"""Offline regression cases for calibrated authoring, single-call review, validation, and lifecycle fixes."""
import json
from types import SimpleNamespace

import dspy
import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence import routes
from adaptive_questioning.evidence.difficulty import COMPLEXITY
from adaptive_questioning.evidence.dspy_modules import (
    CalibratedQuestionModule,
    CalibratedTaskReviewerModule,
    TaskReviewReading,
    VerbalDraft,
)
from adaptive_questioning.evidence.models import Action, BlueprintReview, Mode
from adaptive_questioning.evidence.planning import explicit_task_depth
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, encode_context
from adaptive_questioning.evidence.question_validation import validate_question
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_calibrated_blueprint import Provider, builder
from test_calibrated_interview import _reading, start
from test_evidence_workflow import skill, skill_with_task


@pytest.mark.parametrize("level,d", [("Intern", 1), ("Fresher", 1), ("Junior", 2), ("Middle", 2), ("Senior", 3)])
def test_application_jd_locks_response_not_role(level, d):
    task = "Áp dụng JOIN trong SQL để lấy các đơn hàng kèm tên khách hàng."
    req = skill_with_task("sql", task)
    planner = builder(level)
    obj, = planner.build([req]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (2, d)
    assert planner.provider.calls[0]["entries"][0]["complexity_definition"] == COMPLEXITY[d]
    assert explicit_task_depth(task, []) is None
    assert explicit_task_depth("Áp dụng log để phân tích lỗi.", [Mode.DEBUGGING])[0] == 3


def test_two_pass_blueprint_reviews_draft_and_foundation_shortcut_uses_zero_llm_calls():
    statement = "Áp dụng JOIN trong SQL để lấy các đơn hàng kèm tên khách hàng."
    provider = Provider()
    reviewed = []

    def review(context, keys):
        entry, = json.loads(context)["entries"]
        reviewed.append(entry)
        return BlueprintReview()

    provider.review_blueprint = review
    obj, = builder("Senior", provider).build([skill_with_task("sql", statement)]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (2, 3)
    assert len(provider.calls) == 1 and len(reviewed) == 1

    # Closed foundation topic requires 0 LLM calls.
    zero_provider = Provider()
    zero_provider.blueprint = lambda _: pytest.fail("Foundation topic must bypass LLM drafting")
    zero_provider.review_blueprint = lambda *_: pytest.fail("Foundation topic must bypass LLM review")
    row = skill("docker", jd_skill_name="Docker", jd_evidence_spans=["Có kiến thức về Docker."])
    foundation_obj, = builder("Senior", zero_provider).build([row]).objectives
    assert (foundation_obj.target_depth, foundation_obj.target_difficulty) == (1, 2)


@pytest.mark.parametrize("obs_l,obs_d", [(2, 3), (3, 1), (2, 2)])
def test_retry_receives_axis_revision_and_single_call_review_accepts_second_draft(obs_l, obs_d):
    engine, initial = start(Provider())
    snapshot = initial.snapshot
    ctx = engine._question_context(snapshot, Action.INITIAL)
    contract = ctx["required_question_contract"]
    before = dict(contract)

    lm = dspy.utils.DummyLM([
        {"question": dict(text="Vì sao hai lần tăng biến lại chỉ tăng một đơn vị?", evidence_scope="counter")},
        {"review": _reading(obs_l, obs_d, required_checks=["Thứ tự ghi"]).model_dump()},
        {
            "question": dict(
                text="Hai luồng ghi đè dữ liệu khi khóa hết hạn và bản sao trễ đồng bộ. Nguyên nhân gốc phù hợp với log là gì?",
                evidence_scope="counter-2",
            )
        },
        {"review": _reading(3, 3, required_checks=["Thứ tự ghi"]).model_dump()},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    engine.provider = provider
    result = engine._generate_calibrated_question(ctx, snapshot)
    assert result._rubric_checks == ["Thứ tự ghi"]
    assert result._observed_difficulty == 3
    assert len(lm.history) == 4
    retry_prompt = json.dumps(lm.history[2]["messages"], ensure_ascii=False)
    assert "revision" in retry_prompt and "base_question" in retry_prompt
    assert contract == before and "axis_revision" not in ctx


def test_task_review_reading_rejects_injected_verdict_or_axes():
    base = _reading(2, 2).model_dump()
    for bad in (dict(safety_verdict="TOO_HARD"), dict(observed_depth=1)):
        with pytest.raises(ValidationError):
            TaskReviewReading.model_validate(base | bad)
    lm = dspy.utils.DummyLM([
        {"review": _reading(2, 2, safety_verdict="RUBRIC_MISMATCH", reason="Ngoài phạm vi").model_dump()},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    result = provider.review_question(encode_context(dict(
        question="Áp dụng thế nào?", mode="CODING", variant_contract={"depth": 2, "difficulty": 2},
    )))
    assert (result.verdict, result.observed_depth, result.observed_difficulty) == ("RUBRIC_MISMATCH", 2, 2)


@pytest.mark.parametrize("key,value", [
    ("depth", 2), ("difficulty", 1), ("variant_id", "other"),
    ("coding_spec", {}), ("requires_code", True), ("evidence_role", "TARGET"),
])
def test_verbal_draft_rejects_injected_metadata(key, value):
    with pytest.raises(ValidationError):
        VerbalDraft.model_validate({"text": "Vì sao có hai lần ghi?", "evidence_scope": "case", key: value})


@pytest.mark.parametrize("text", [
    "Với lớp Calc ở trên, hãy giải thích bằng lời lớp làm gì?",
    "Dựa trên đoạn mã và hành vi quan sát, hãy giải thích nguyên nhân gốc của hiện tượng này?",
    "Với đoạn mã dùng ArrayList và for-each, mong đợi in [a, c] nhưng thực tế ném ConcurrentModificationException. Vì sao?",
])
def test_dangling_opening_references_are_blocked(text):
    engine, first = start(Provider())
    ctx = engine._question_context(first.snapshot, Action.INITIAL)
    q = engine.provider.question(encode_context(ctx)).model_copy(update={"text": text})
    assert validate_question(q, ctx).missing_code
    assert not validate_question(q.model_copy(update={"text": "```java\nclass Calc {}\n```\n" + text}), ctx).missing_code
    assert not validate_question(q, ctx | {"action": Action.FOLLOW_UP}).missing_code


def test_calibrated_generation_caps_at_two_attempts_and_picks_best_candidate():
    provider = Provider()
    provider.repair_question = lambda _: pytest.fail("No legacy editor pass")
    review = provider.review_question
    # Attempt 1: off on both L and D (loss = 10 + 6 = 16); Attempt 2: exact L, D off by 1 (loss = 3).
    obs = iter([(2, 1), (3, 2)])

    def measure(raw):
        l, d = next(obs)
        return review(raw).model_copy(update={"observed_depth": l, "observed_difficulty": d})

    provider.review_question = measure
    _, res = start(provider)
    turn = res.snapshot.pending_turn
    assert provider.question_number == 2
    assert not turn.local_reserve
    assert turn.observed_difficulty == 2


def test_fall_back_to_jd_preserves_axis_revision():
    ctx = {
        "verification_context": {"jd_excerpt": "Phân tích lỗi Java.", "detail_to_verify": "Dự án A", "project": "A"},
        "cv_evidence": ["Dự án A dùng Java"],
        "axis_revision": {"depth": {"observed": 2, "target": 3}, "difficulty": {"observed": 3, "target": 3}},
    }
    assert EvidenceWorkflow._fall_back_to_jd(ctx) is True
    assert "detail_to_verify" not in ctx["verification_context"]
    assert ctx["axis_revision"]["depth"]["target"] == 3


def test_routes_workflow_closes_previous_executor_on_revision_change(monkeypatch):
    closed = []

    class _DummyWorkflow:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True
            closed.append(self)

    monkeypatch.setattr(routes, "_create_workflow", _DummyWorkflow)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    tok1 = routes.active.set(SimpleNamespace(revision="rev-1"))
    try:
        first = routes.workflow(request)
    finally:
        routes.active.reset(tok1)
    tok2 = routes.active.set(SimpleNamespace(revision="rev-2"))
    try:
        second = routes.workflow(request)
    finally:
        routes.active.reset(tok2)
    assert first is not second
    assert first.closed is True and closed == [first]


def test_vietnamese_voice_and_inline_jd_prefix_regressions():
    engine, initial = start(Provider(), channel="VOICE")
    ctx = engine._question_context(initial.snapshot, Action.INITIAL)
    ctx["verification_context"] = {"jd_excerpt": "Phân tích lỗi Java."}
    q = engine.provider.question(encode_context(ctx))
    prefix = "Liên hệ JD về Java: "
    question = q.model_copy(update={"text": prefix + "vì sao hai luồng có thể ghi đè cùng một giá trị?"})
    assert not validate_question(question, ctx).all_errors
    code = q.model_copy(update={"text": prefix + "hãy nêu câu lệnh Java cụ thể và cho biết giá trị trả về."})
    assert any("source syntax" in s for s in validate_question(code, ctx).hard_errors)
    english = q.model_copy(update={"text": "JD có ghi Java. Explain how the cache and the database interact."})
    assert any("Vietnamese" in s for s in validate_question(english, ctx).hard_errors)
    # Calibrated VOICE allows up to voice_word_limits(ctx)[1] (135 words with JD framing), not hardcoded 90.
    medium = prefix + " ".join(["từ"] * 95) + "?"
    assert not validate_question(q.model_copy(update={"text": medium}), ctx).hard_errors
