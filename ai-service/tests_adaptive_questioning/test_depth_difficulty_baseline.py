"""Depth/difficulty baseline fixture contracts for Pure Calibrated V1."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.assessment import apply_judgment, assess
from adaptive_questioning.evidence.models import Assessment, InterviewOpening, Judgment, Observation, Snapshot
from adaptive_questioning.evidence.planning import BlueprintBuilder
from test_evidence_workflow import ScriptedProvider, skill, skill_with_task


FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/interview/depth_difficulty.json"
BASELINE = json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("level", BASELINE["levels"])
def test_unknown_seniority_blueprint_keeps_one_fallback_for_all_titles(level):
    builder = BlueprintBuilder(ScriptedProvider())
    opening = InterviewOpening(role_title=level["title"])
    jd = BASELINE["jd"]
    row = skill("java", jd_skill_name="Java", jd_evidence_spans=[jd["skill_only"]])
    assert builder.build([row], opening).objectives[0].target_depth == 2
    task = skill_with_task("java", jd["task"])
    assert builder.build([task], opening).objectives[0].target_depth == 3


def test_legacy_uncalibrated_snapshot_is_rejected_by_pure_calibrated_v1():
    with pytest.raises(ValidationError):
        Snapshot.model_validate(BASELINE["legacy_snapshot"])


@pytest.mark.parametrize("case", BASELINE["cases"])
def test_calibrated_v1_ledger_tracks_both_depth_and_difficulty_independently(case):
    data = deepcopy(BASELINE["legacy_snapshot"])
    data.update(calibration_version="v1", seniority={"target_seniority": "SENIOR", "source": "USER_CONFIRMED"})
    state_raw = data["objectives"]["java-task"]
    obj_raw = state_raw["objective"]
    obj_raw.update(
        target_difficulty=5,
        difficulty_basis="ROLE_SENIORITY",
        difficulty_rationale="Senior",
        difficulty_profile={
            "scope": "Java",
            "constraints": ["Đồng thời"],
            "ambiguity": "Thứ tự chưa rõ",
            "autonomy": "Tự xác định",
            "technical_complexity": "Truy cập đồng thời",
        },
    )
    crit = obj_raw["criteria"][0]
    crit["variants"] = [
        dict(variant_id="target", depth=3, difficulty=5, evidence_role="TARGET",
             task_features="Target case", expected_evidence=crit["at_target"]),
        dict(variant_id="case_var", depth=case["depth"], difficulty=case["difficulty"],
             evidence_role=case["role"], task_features="Case features",
             expected_evidence=crit["at_target"] if case["role"] == "TARGET" else crit["above_target"]),
    ]
    if case["role"] == "INVALID":
        with pytest.raises(ValidationError):
            Snapshot.model_validate(data)
        return
    if case["role"] == "TARGET":
        crit["variants"].pop()
    for item in [data["turns"][0], state_raw["evidence_history"][0], state_raw["criterion_results"]["java-c1"]]:
        item.update(question_difficulty=5, evidence_role="TARGET", variant_id="target")
    snapshot = Snapshot.model_validate(data)
    state = snapshot.objectives["java-task"]
    assert assess(state) == Assessment.AT
    evidence, = state.evidence_history
    state.evidence_history.clear()
    state.criterion_results.clear()
    state.turns_spent = 0
    turn, = snapshot.turns
    turn.question_depth = case["depth"]
    turn.question_difficulty = case["difficulty"]
    turn.evidence_role = case["role"]
    turn.variant_id = "target" if case["role"] == "TARGET" else "case_var"
    if case["role"] == "DIAGNOSTIC":
        turn.action = "SIMPLIFY" if case["depth"] == 3 else "ASK_EASIER"
    elif case["role"] == "EXTENSION":
        turn.action = "PROBE_DEEPER"
    turn.judgment = Judgment(feedback="Đã phân tích.", observations=[
        Observation.model_validate(evidence.model_dump(include={
            "criterion_id", "response_excerpt", "observation", "performance", "rationale",
        }))
    ])
    apply_judgment(state, turn, snapshot.policy)
    assert (state.assessment == Assessment.AT) is (case["role"] == "TARGET")
    assert state.evidence_history[0].question_difficulty == case["difficulty"]
