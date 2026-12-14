"""Offline regression cases for calibrated authoring, single-call review, and validation."""
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.blueprint_scope import JDOutcomes
from adaptive_questioning.evidence.dspy_modules import VerbalDraft
from adaptive_questioning.evidence.models import Action, Mode
from adaptive_questioning.evidence.planning import explicit_task_depth, requirements_for
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, encode_context
from adaptive_questioning.evidence.rubric_calibration import COMPLEXITY
from adaptive_questioning.evidence.question_material import TaskReviewReading, false_removal_premise
from adaptive_questioning.evidence.question_validation import validate_question
from test_calibrated_blueprint import Provider, builder
from test_calibrated_interview import start
from test_evidence_workflow import skill_with_task
from test_question_material import reading


@pytest.mark.parametrize("level,d", [("Intern", 1), ("Fresher", 1), ("Junior", 2), ("Middle", 2), ("Senior", 3)])
def test_application_jd_locks_response_not_role(level, d):
    task = "Áp dụng JOIN trong SQL để lấy các đơn hàng kèm tên khách hàng."
    req = skill_with_task("sql", task)
    planner = builder(level)
    payload = planner._batch_payload(requirements_for([req]))
    key, = payload["requirements"]
    assert payload["explicit_target_depths"][key] == 2
    assert payload["calibration_targets"][key]["target_difficulty"] == d
    obj, = planner.build([req]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (2, d)
    assert planner.provider.calls[0]["entries"][key]["complexity"] == COMPLEXITY[d]
    assert "difficulty_dimensions" not in obj.criteria[0].variants[0]
    assert explicit_task_depth(task, []) is None
    assert explicit_task_depth("Áp dụng log để phân tích lỗi.", [Mode.DEBUGGING], calibrated=True)[0] == 3


def test_verbatim_single_application_reuses_source_and_still_reviews():
    statement = "Áp dụng JOIN trong SQL để lấy các đơn hàng kèm tên khách hàng."
    provider = Provider()
    reviewed = []

    def extract(context):
        key, = json.loads(context)["requirements"]
        return [JDOutcomes(requirement_id=key, outcomes=[dict(source=statement, outcome=statement)])]

    def review(context, keys):
        entry, = json.loads(context)["entries"]
        reviewed.append(entry["task_minimum"])
        return {}

    provider.extract_blueprint_outcomes = extract
    provider.prepare_task_minima = lambda _: pytest.fail("Redundant minimum interpretation")
    provider.review_blueprint = review
    obj, = builder("Senior", provider).build([skill_with_task("sql", statement)]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (2, 3)
    assert reviewed[0]["outcomes"][0]["source"] == statement
    assert obj.criteria[0].at_target == statement
    assert obj.suitable_modes[0].mode == Mode.TECHNICAL_EXPLANATION


@pytest.mark.parametrize("obs_l,obs_d", [(2, 3), (3, 1), (2, 2)])
def test_retry_receives_axis_revision_and_single_call_review_accepts_second_draft(obs_l, obs_d):
    engine, initial = start(Provider())
    snapshot = initial.snapshot
    ctx = engine._question_context(snapshot, Action.INITIAL)
    contract = ctx["required_question_contract"]
    before = dict(contract)
    provider = object.__new__(DSPyAssessmentProvider)
    provider.alignment_lm = provider.question_lm = provider.question_retry_lm = None
    calls = []
    stems = iter([
        "Vì sao hai lần tăng biến lại chỉ tăng một đơn vị?",
        "Hai luồng ghi đè dữ liệu khi khóa hết hạn và bản sao trễ đồng bộ. Nguyên nhân gốc phù hợp với log là gì?",
    ])
    observed = iter([(obs_l, obs_d), (3, 3)])

    def predict(op, module, context, **kwargs):
        calls.append((op, json.loads(context)))
        if op == "question":
            return SimpleNamespace(question=dict(text=next(stems), evidence_scope="counter"))
        l, d = next(observed)
        return SimpleNamespace(review=reading(l, d, required_checks=["Thứ tự ghi"]))

    provider._structured = predict
    engine.provider = provider
    result = engine._generate_calibrated_question(ctx, snapshot)
    assert result._rubric_checks == ["Thứ tự ghi"]
    assert result._observed_difficulty == 3
    assert [op for op, _ in calls] == ["question", "alignment", "question", "alignment"]
    revision = calls[2][1]["revision"]
    assert revision["base_question"] == calls[1][1]["question"]
    assert (revision["depth"]["observed"], revision["depth"]["target"]) == (obs_l, 3)
    assert (revision["difficulty"]["observed"], revision["difficulty"]["target"]) == (obs_d, 3)
    assert contract == before and "axis_revision" not in ctx


def test_task_review_reading_rejects_injected_verdict_or_axes():
    base = reading(2, 2).model_dump()
    for bad in (dict(safety_verdict="TOO_HARD"), dict(observed_depth=1)):
        with pytest.raises(ValidationError):
            TaskReviewReading.model_validate(base | bad)
    provider = object.__new__(DSPyAssessmentProvider)
    provider.alignment_lm = None
    provider._structured = lambda *a, **kw: SimpleNamespace(
        review=reading(2, 2, safety_verdict="RUBRIC_MISMATCH", reason="Ngoài phạm vi")
    )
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


@pytest.mark.parametrize("clause", ["không   ném", "nếu ném", "có   ném"])
def test_hypothetical_or_negated_exception_is_not_an_assertion(clause):
    assert not false_removal_premise(f'ArrayList [A, B, C], for-each xóa "B", {clause} ConcurrentModificationException.')


def test_calibrated_generation_caps_at_two_attempts_and_picks_best_candidate():
    provider = Provider()
    provider.repair_question = lambda _: pytest.fail("No legacy editor pass")
    review = provider.review_question
    # Attempt 1: off on both L and D (loss = 10 + 6 = 16); Attempt 2: exact L, D off by 1 (loss = 3).
    obs = iter([(2, 1), (3, 2)])

    def measure(raw):
        l, d = next(obs)
        return review(raw) | {"observed_depth": l, "observed_difficulty": d}

    provider.review_question = measure
    _, res = start(provider)
    turn = res.snapshot.pending_turn
    assert provider.question_number == 2
    assert not turn.local_reserve
    assert turn.observed_difficulty == 2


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
