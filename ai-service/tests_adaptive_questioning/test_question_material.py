"""Tests for single-call blind observation & safety review plus deterministic premise checks."""
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.question_material import (
    ComplexityCheck,
    Observation,
    TaskReviewReading,
    axis_verdict,
    false_removal_premise,
    inconsistent_index_claim,
    visible_task,
)


def complexity(tier: int) -> dict:
    return {
        "multiple_interacting_rules": tier >= 2,
        "coupled_states_or_conflict": tier >= 3,
    }


def reading(depth: int = 3, difficulty: int = 2, *, coherent: bool = True,
            safety_verdict: str = "ALIGNED", reason: str = "",
            required_checks: list[str] | None = None) -> TaskReviewReading:
    kind = {1: "EXPLAIN", 2: "APPLY", 3: "DIAGNOSE", 4: "DESIGN"}[depth]
    return TaskReviewReading(
        response_kind=kind,
        depth_evidence="Hành vi phù hợp mức độ yêu cầu",
        complexity=ComplexityCheck(**complexity(difficulty)),
        difficulty_evidence="Số quy tắc và trạng thái tương tác",
        coherent=coherent,
        premise_check="Dữ kiện nhất quán và đủ để trả lời",
        safety_verdict=safety_verdict,
        reason=reason,
        required_checks=["Chỉ ra nguyên nhân gốc"] if required_checks is None else required_checks,
    )


def observation(**changes) -> Observation:
    return Observation.model_validate({
        "observed_depth": 3,
        "observed_difficulty": 2,
        "coherent": True,
        "depth_evidence": "Tìm nguyên nhân",
        "difficulty_evidence": "Hai điều kiện độc lập",
        "premise_check": "Có đủ dữ kiện",
        **changes,
    })


@pytest.mark.parametrize("changes,expected", [
    ({}, "ALIGNED"),
    ({"observed_depth": 2}, "WRONG_DEPTH"),
    ({"observed_difficulty": 1}, "TOO_EASY"),
    ({"observed_difficulty": 3}, "TOO_HARD"),
    ({"observed_depth": 2, "observed_difficulty": 1}, "WRONG_DEPTH"),
    ({"coherent": False, "observed_depth": 1}, "UNANSWERABLE"),
])
def test_independent_errors_are_not_compensated_by_the_other_axis(changes, expected):
    assert axis_verdict(observation(**changes), {"depth": 3, "difficulty": 2})[0] == expected


@pytest.mark.parametrize("key,value", [
    ("observed_depth", 5),
    ("observed_depth", True),
    ("observed_difficulty", 0),
    ("observed_difficulty", "2"),
    ("coherent", "true"),
    ("depth_evidence", "  "),
    ("difficulty_evidence", " "),
    ("premise_check", ""),
])
def test_missing_or_coerced_evidence_fails_closed(key, value):
    with pytest.raises(ValidationError):
        observation(**{key: value})


def test_observer_never_gets_target_axes_private_checks_or_earlier_answers():
    payload = dict(
        question="Bước nào sai?",
        skill_id="python",
        mode="DEBUGGING",
        interaction_mode="TEXT",
        action="CLARIFY",
        history=[
            {"question": "unrelated"},
            {"question": "Gốc", "answer": "secret-answer", "difficulty": 3},
        ],
        variant_contract={"depth": 3, "difficulty": 3, "variant_id": "target", "task_features": "secret-feature"},
        target_depth=3,
        criterion={"criterion_id": "c1", "description": "Gỡ lỗi", "at_target": "Chỉ ra lỗi"},
        cv_evidence=["private-cv"],
        probe_reason="secret-probe",
        coding_spec=dict(
            language="python",
            starter_code="def f(): pass",
            entry_point="f",
            sample_tests=[dict(input_data="1", expected_output="2")],
            hidden_tests=[dict(name="secret-hidden", expected_output="secret-hidden")],
            reference_solution="secret-solution",
        ),
    )
    visible = visible_task(payload)
    assert set(visible) == {"question", "skill_id", "mode", "interaction_mode", "action", "criterion", "material", "original_question"}
    assert visible["original_question"] == "Gốc" and visible["material"]["sample_tests"]
    text = json.dumps(visible)
    for private in ("reference_solution", "hidden_tests", "secret-answer", "secret-feature", "private-cv",
                    "secret-probe", "secret-hidden", "secret-solution", "variant_id", "target_depth", "difficulty"):
        assert private not in text
    assert "original_question" not in visible_task(payload | {"action": "FOLLOW_UP"})


@pytest.mark.parametrize("coherent,observed_d,safety,expected", [
    (False, 2, "ALIGNED", "UNANSWERABLE"),
    (True, 1, "ALIGNED", "TOO_EASY"),
    (True, 3, "ALIGNED", "TOO_HARD"),
    (True, 2, "WRONG_SKILL", "WRONG_SKILL"),
    (True, 2, "GIVES_SOLUTION", "GIVES_SOLUTION"),
    (True, 2, "ALIGNED", "ALIGNED"),
])
def test_single_call_technical_review_combines_safety_and_blind_axes(coherent, observed_d, safety, expected):
    provider = object.__new__(DSPyAssessmentProvider)
    provider.alignment_lm = None
    calls = []

    def predict(op, module, context, **kwargs):
        calls.append((op, json.loads(context)))
        return SimpleNamespace(review=reading(3, observed_d, coherent=coherent, safety_verdict=safety, reason="chi tiết"))

    provider._structured = predict
    data = dict(question="Vì sao giá trị bị mất?", skill_id="java", mode="DEBUGGING",
                variant_contract={"depth": 3, "difficulty": 2})
    result = provider.review_question(json.dumps(data))
    assert result.verdict == expected
    assert len(calls) == 1 and calls[0][0] == "alignment"
    assert "variant_contract" not in calls[0][1]
    if safety == "ALIGNED" and coherent:
        assert result.required_checks == ["Chỉ ra nguyên nhân gốc"]


@pytest.mark.parametrize("l,action", list(enumerate(("EXPLAIN", "APPLY", "DIAGNOSE", "DESIGN"), 1)))
@pytest.mark.parametrize("d", range(1, 4))
def test_all_blind_response_and_complexity_combinations_are_reachable(l, action, d):
    item = reading(l, d)
    observed = item.measure()
    assert (observed.observed_depth, observed.observed_difficulty) == (l, d)
    assert axis_verdict(observed, dict(depth=l, difficulty=d))[0] == "ALIGNED"
    assert axis_verdict(observed, dict(depth=l % 4 + 1, difficulty=d))[0] == "WRONG_DEPTH"
    assert axis_verdict(observed, dict(depth=l, difficulty=d % 3 + 1))[0] != "ALIGNED"
    with pytest.raises(ValidationError):
        TaskReviewReading.model_validate(item.model_dump() | {"observed_difficulty": d})


@pytest.mark.parametrize("key", list(ComplexityCheck.model_fields))
def test_missing_or_coerced_complexity_flags_fail_closed(key):
    data = complexity(1)
    del data[key]
    with pytest.raises(ValidationError):
        ComplexityCheck.model_validate(data)
    with pytest.raises(ValidationError):
        ComplexityCheck.model_validate(data | {key: "true"})


def test_coupled_states_takes_priority_over_two_rules():
    assert ComplexityCheck(multiple_interacting_rules=False, coupled_states_or_conflict=False).difficulty() == 1
    assert ComplexityCheck(multiple_interacting_rules=True, coupled_states_or_conflict=False).difficulty() == 2
    assert ComplexityCheck(multiple_interacting_rules=False, coupled_states_or_conflict=True).difficulty() == 3
    assert ComplexityCheck(multiple_interacting_rules=True, coupled_states_or_conflict=True).difficulty() == 3


@pytest.mark.parametrize("source", ["List.of", "Arrays.asList"])
@pytest.mark.parametrize("values,removed,wrong", [
    ('"A","B"', "A", True),
    ('"A","B","C"', "B", True),
    ('"A","B","C"', "A", False),
    ('"An","Binh","Cuong"', "Binh", True),
    ('"A","A","B"', "A", False),
])
def test_regression_java_fail_fast_claim(source, values, removed, wrong):
    code = f'List<String> xs = new ArrayList<>({source}({values})); ' \
           f'for (String x : xs) {{if (x.equals("{removed}")) xs.remove(x);}}'
    assert false_removal_premise("Mã ném ra ConcurrentModificationException. " + code) is wrong
    assert not false_removal_premise("Mã không ném ConcurrentModificationException. " + code)
    assert not false_removal_premise("Mã có ném ConcurrentModificationException không? " + code)


@pytest.mark.parametrize("text", [
    'ArrayList [A, B, C], vòng for-each xóa "B" khi gặp, thực tế ném ConcurrentModificationException.',
    'ArrayList ["A","B","C"], dùng for-each và xs.remove("B") thì ném ConcurrentModificationException.',
    'xs=new ArrayList<>();xs.add("A");xs.add("B");xs.add("C"); for(String z:xs) if(z.equals("B")) '
    'xs.remove(z); thực tế ném ConcurrentModificationException.',
])
def test_unsupported_java_premise_in_prose_and_incremental_initialization(text):
    assert false_removal_premise(text)
    assert not false_removal_premise(text.replace("ném ", "không ném "))


@pytest.mark.parametrize("tail,invalid", [
    ("nhưng get(0) lại trả về A.", True),
    ("và get(2) trả về B.", False),
    ("nhưng get(3) trả về B.", True),
    ("nhưng get(0) lại trả về A?", False),
    ("sau đó xóa C và get(0) trả về A.", False),
])
def test_literal_read_consistency(tail, invalid):
    assert inconsistent_index_claim("Danh sách thành [C, A, B] " + tail) is invalid
