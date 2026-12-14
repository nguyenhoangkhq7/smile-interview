"""Prompt serialization checks for the 3-tier L1-L4 x D1-D3 calibrated question pipeline."""
import json
from itertools import product

import pytest

from adaptive_questioning.evidence.dspy_modules import build_question_inputs
from adaptive_questioning.evidence.models import Action, Mode
from adaptive_questioning.evidence.question_calibration import question_pattern, task_realization
from test_calibrated_blueprint import Provider
from test_calibrated_interview import start
from test_evidence_workflow import answer


def prompt(depth, difficulty, *, action="INITIAL", mode="TECHNICAL_EXPLANATION", **extra):
    contract = dict(depth=depth, mode=mode, criterion_ids=["c"])
    if difficulty is not None:
        contract.update(difficulty=difficulty, task_features="Giữ nguyên dữ kiện của rubric.")
    context = dict(action=action, required_question_contract=contract, **extra)
    _, fields = build_question_inputs(json.dumps(context))
    payload = json.loads(fields["question_contract"])
    assert payload["required_question_contract"] == contract
    return payload


@pytest.mark.parametrize("depth,difficulty", list(product(range(1, 5), range(1, 4))))
def test_one_action_and_one_complexity_across_the_3_tier_matrix(depth, difficulty):
    pattern = prompt(depth, difficulty)["question_pattern"]
    row = [prompt(depth, d)["question_pattern"] for d in range(1, 4)]
    col = [prompt(l, difficulty)["question_pattern"] for l in range(1, 5)]
    assert len({item["required_response"] for item in row}) == 1
    assert len({item["visible_complexity"] for item in row}) == 3
    assert len({item["required_response"] for item in col}) == 4
    assert len({item["visible_complexity"] for item in col}) == 1
    assert pattern["realization"] == task_realization(depth, difficulty)
    assert len({item["realization"] for item in row}) == 3
    assert len({item["realization"] for item in col}) == 4
    neighbor = pattern["contrast_only"]
    assert abs(neighbor["difficulty"] - difficulty) == 1
    assert neighbor["example"] == row[neighbor["difficulty"] - 1]["example_at_requested_difficulty"]


@pytest.mark.parametrize("mode", [m for m in Mode if m != Mode.BEHAVIORAL])
@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
def test_repairs_keep_the_approved_pair_and_channel(mode, channel):
    args = dict(mode=mode, interaction_mode=channel)
    base = prompt(2, 3, **args)
    retry = prompt(2, 3, validation_error="TOO_EASY", rejected_draft="ignored", **args)
    assert retry == base
    assert retry["interaction_mode"] == channel
    assert "L2" in retry["question_pattern"]["required_response"]


@pytest.mark.parametrize("mode", [Mode.CODING, Mode.DESIGN, Mode.DEBUGGING])
def test_spoken_opening_does_not_request_optional_code_or_architecture(mode):
    engine, initial = start(Provider(), channel="VOICE", level="Intern")
    snapshot = initial.snapshot
    state = snapshot.objectives[snapshot.queue[0]]
    state.selected_mode = state.objective.suitable_modes[0].mode = mode
    ctx = engine._question_context(snapshot, Action.INITIAL)
    assert "Spoken facts only" in ctx["question_guidance"]
    for phrase in ("optionally populate", "architectural decision", "typed pseudocode"):
        assert phrase not in ctx["question_guidance"]


def test_no_technical_example_for_legacy_clarification_or_behavioral():
    assert "question_pattern" not in prompt(2, None)
    assert "question_pattern" not in prompt(3, 2, action=Action.CLARIFY)
    assert "question_pattern" not in prompt(2, 3, mode=Mode.BEHAVIORAL)


def test_application_with_or_without_runner_preserves_axes():
    contract = dict(depth=2, difficulty=2, mode=Mode.TECHNICAL_EXPLANATION)
    verbal = question_pattern(contract, "INITIAL")
    executable = question_pattern(contract | dict(mode=Mode.CODING, execution_contract="python"), "INITIAL")
    assert "bằng lời" in verbal.pop("deliverable")
    assert "hàm hoặc truy vấn" in executable.pop("deliverable")
    assert verbal == executable


def test_diagnostic_uses_actual_difficulty_after_routing():
    provider = Provider()
    engine, first = start(provider, questions=3)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    captured = []
    generate = provider.question

    def capture(context):
        _, fields = build_question_inputs(context)
        captured.append(json.loads(fields["question_contract"]))
        return generate(context)

    provider.question = capture
    snapshot = answer(engine, first.snapshot, "Thao tác này không thể bị ghi đè.").snapshot
    assert snapshot.pending_turn.action == Action.SIMPLIFY
    pattern = captured[-1]["question_pattern"]
    assert pattern["required_response"] == prompt(3, 2)["question_pattern"]["required_response"]
    assert pattern["realization"] == task_realization(3, 2)
    assert "design_standard" not in captured[-1]
    assert "difficulty_profile" not in captured[-1]["required_question_contract"]
