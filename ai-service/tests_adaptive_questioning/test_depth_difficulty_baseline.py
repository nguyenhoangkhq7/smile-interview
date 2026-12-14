"""PR 0: capture V2 semantics without attaching new fields to historical evidence."""
import json
from pathlib import Path

import pytest

from adaptive_questioning.evidence.assessment import apply_judgment, assess
from adaptive_questioning.evidence.models import Assessment, InterviewOpening, Judgment, Observation, Snapshot
from adaptive_questioning.evidence.planning import BlueprintBuilder
from test_evidence_workflow import ScriptedProvider, skill, skill_with_task


FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/interview/depth_difficulty.json"
BASELINE = json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("level", BASELINE["levels"])
def test_legacy_blueprint_keeps_one_fallback_for_all_titles(level):
    builder = BlueprintBuilder(ScriptedProvider())
    opening = InterviewOpening(role_title=level["title"])
    jd = BASELINE["jd"]
    row = skill("java", jd_skill_name="Java", jd_evidence_spans=[jd["skill_only"]])
    assert builder.build([row], opening).objectives[0].target_depth == 2
    task = skill_with_task("java", jd["task"])
    assert builder.build([task], opening).objectives[0].target_depth == 3


@pytest.mark.parametrize("case", BASELINE["cases"])
def test_legacy_ledger_only_knows_depth(case):
    snapshot = Snapshot.model_validate(BASELINE["legacy_snapshot"])
    state = snapshot.objectives["java-task"]
    assert assess(state) == Assessment.AT
    evidence, = state.evidence_history
    state.evidence_history.clear()
    state.criterion_results.clear()
    state.turns_spent = 0
    turn, = snapshot.turns
    turn.question_depth = case["depth"]
    turn.judgment = Judgment(feedback="Đã phân tích.", observations=[
        Observation.model_validate(evidence.model_dump(include={
            "criterion_id", "response_excerpt", "observation", "performance", "rationale",
        }))
    ])
    apply_judgment(state, turn, snapshot.policy)
    assert (state.assessment == Assessment.AT) is case["legacy_at"]
    assert "question_difficulty" not in state.evidence_history[0].model_dump()
