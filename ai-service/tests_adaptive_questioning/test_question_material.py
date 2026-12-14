"""Tests for single-call blind observation & safety review in Pure Calibrated V1."""
import json

import dspy
import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.dspy_modules import (
    ComplexityCheck,
    TaskAxisObservation as Observation,
    TaskReviewReading,
)
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.question_calibration import axis_verdict, visible_task


def complexity(tier: int) -> dict:
    return {
        "multiple_interacting_rules": tier >= 2,
        "coupled_states_or_conflict": tier >= 3,
    }


def reading(
    depth: int = 3,
    difficulty: int = 2,
    *,
    coherent: bool = True,
    safety_verdict: str = "ALIGNED",
    reason: str = "",
    required_checks: list[str] | None = None,
) -> TaskReviewReading:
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


def test_visible_task_hides_target_axes_and_secrets_while_preserving_action_context():
    payload = dict(
        question="Bước nào sai?",
        skill_id="python",
        mode="DEBUGGING",
        interaction_mode="TEXT",
        action="CLARIFY",
        history=[
            {"question": "unrelated"},
            {"question": "Gốc", "answer": "prior-candidate-reply", "difficulty": 3},
        ],
        clarification_focus={"criterion_id": "c1", "missing_details": ["thiếu trường hợp biên"]},
        variant_contract={"depth": 3, "difficulty": 3, "variant_id": "target", "task_features": "secret-feature"},
        target_depth=3,
        criterion={"criterion_id": "c1", "at_target": "Chỉ ra lỗi"},
        cv_evidence=["private-cv"],
        verification_context={"jd_excerpt": "Gỡ lỗi Python", "detail_to_verify": "Dự án A"},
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
    # CLARIFY preserves original_question, candidate_prior_answer, and clarification_focus to check grounding
    assert visible["original_question"] == "Gốc"
    assert visible["candidate_prior_answer"] == "prior-candidate-reply"
    assert visible["clarification_focus"]["missing_details"] == ["thiếu trường hợp biên"]
    assert visible["material"]["sample_tests"]
    text = json.dumps(visible)
    for private in ("reference_solution", "hidden_tests", "secret-feature", "private-cv",
                    "secret-probe", "secret-hidden", "secret-solution", "variant_id", "target_depth", "difficulty"):
        assert private not in text

    # INITIAL preserves verification_context & cv_evidence but never prior answers or target axes
    initial_visible = visible_task(payload | {"action": "INITIAL"})
    assert "verification_context" in initial_visible and "cv_evidence" in initial_visible
    assert "original_question" not in initial_visible and "candidate_prior_answer" not in initial_visible
    assert "variant_id" not in json.dumps(initial_visible) and "target_depth" not in json.dumps(initial_visible)

    # FOLLOW_UP omits original_question and clarification_focus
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
    lm = dspy.utils.DummyLM([
        {"review": reading(3, observed_d, coherent=coherent, safety_verdict=safety, reason="chi tiết").model_dump()},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    data = dict(
        question="Vì sao giá trị bị mất?",
        skill_id="java",
        mode="DEBUGGING",
        variant_contract={"depth": 3, "difficulty": 2},
    )
    result = provider.review_question(json.dumps(data))
    assert result.verdict == expected
    assert len(lm.history) == 1
    assert "variant_contract" not in json.dumps(lm.history[0]["messages"], ensure_ascii=False)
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
