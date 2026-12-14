"""Stage 2 BlueprintBuilder 2-pass Calibrated V1 batching, review, schema, and resilience tests."""
import json
from threading import Barrier, Lock

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.dspy_modules import (
    BlueprintReviewSignature,
    LockedTaskRubricSignature,
    ObjectiveBlueprintDraft,
    SkillRubricSignature,
)
from adaptive_questioning.evidence.models import BlueprintReview, Mode, VerificationSources
from adaptive_questioning.evidence.planning import (
    BLUEPRINT_BATCH_SIZE,
    BlueprintBuilder,
    diagnosis_only,
    explicit_task_depth,
    requirements_for,
    task_intent_modes,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, skill


def test_two_pass_dspy_blueprint_draft_and_review_produce_calibrated_v1_objective():
    source = "Kinh nghiệm phát triển API với Go, SQL và Redis."
    target = "Giải thích cách lấy đúng tập dữ liệu cho API bằng SQL."
    draft = {
        "requirement_id": "sql:inferred",
        "target_depth": 2,
        "depth_rationale": "Vận dụng SQL trong bối cảnh API.",
        "extension_depth": None,
        "source_excerpt": source,
        "criteria": [{
            "below_target": "Lấy sai dữ liệu theo điều kiện của API.",
            "at_target": target,
            "above_target": "Xử lý đúng một điều kiện lọc bổ sung.",
            "task_features": "Kết hợp hai điều kiện truy vấn API.",
            "essential": True,
        }],
        "suitable_modes": [{"mode": "TECHNICAL_EXPLANATION"}],
        "estimated_seconds": 120,
    }
    review = {
        "requirement_id": "sql:inferred",
        "verdict": "ALIGNED",
        "rubric_correction": "",
        "depth": 2,
        "criteria_modes": [{"criterion": 1, "modes": ["TECHNICAL_EXPLANATION"]}],
    }
    lm = dspy.utils.DummyLM([{"objectives": [draft]}, {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    result = BlueprintBuilder(provider).build([skill("sql", jd_skill_name="SQL", jd_evidence_spans=[source])])
    obj, = result.objectives
    assert len(obj.criteria) == 1 and obj.criteria[0].at_target == target
    assert obj.criteria[0].variants[0].evidence_role == "TARGET"
    assert len(lm.history) == 2  # Exactly 2 passes: Draft + Independent Review


def test_dspy_blueprint_schema_omits_builder_owned_fields():
    schema = ObjectiveBlueprintDraft.model_json_schema()
    assert {
        "objective_id", "claim", "inferred", "requirement_kind",
        "jd_evidence_spans", "extension_criterion_ids", "rubric_version",
    }.isdisjoint(schema["properties"])
    assert "criterion_id" not in schema["$defs"]["CriterionBlueprintDraft"]["properties"]
    assert "objectives" in LockedTaskRubricSignature.output_fields
    assert "objectives" in SkillRubricSignature.output_fields
    assert "entries" in BlueprintReviewSignature.output_fields


def test_foundation_skill_shortcut_uses_zero_llm_calls_over_http():
    claim = "Có kiến thức Java."
    lm = dspy.utils.DummyLM([])
    lm.adapter = dspy.JSONAdapter()
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(DSPyAssessmentProvider(lm=lm, compiled_dir=None))

    interview_skill = skill("java", jd_skill_name="Java", jd_evidence_spans=[claim])
    with TestClient(app) as client:
        result = client.post("/api/v2/interview/blueprint", json={
            "skills": [interview_skill.model_dump(mode="json")],
        })

    assert result.status_code == 200, result.text
    objective, = result.json()["objectives"]
    assert objective["claim"] == claim
    assert objective["target_depth"] == 1 and objective["depth_evidence_spans"] == [claim]
    assert "description" not in objective["criteria"][0]
    assert "required_proficiency" not in objective
    assert len(lm.history) == 0


def test_large_profile_prepares_all_requirements_in_bounded_parallel_calls():
    class RecordingProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.calls = []
            self.lock = Lock()
            self.first_wave = Barrier(3)

        def blueprint(self, context):
            entries = json.loads(context)["entries"]
            with self.lock:
                self.calls.append(entries)
                first_wave = len(self.calls) <= 3
            if first_wave:
                self.first_wave.wait(timeout=5)
            return super().blueprint(context)

    skills = [skill(f"skill-{index}") for index in range(18)]
    provider = RecordingProvider()
    result = BlueprintBuilder(provider).build(skills)
    expected = requirements_for(skills)
    assert [objective.requirement_id for objective in result.objectives] == list(expected)
    assert len({objective.objective_id for objective in result.objectives}) == 18
    assert max(len(call) for call in provider.calls) <= BLUEPRINT_BATCH_SIZE
    assert sum(len(call) for call in provider.calls) == len(expected)
    assert {objective.skill_id for objective in result.objectives} == {item.jd_skill_id for item in skills}


def test_past_story_and_technical_conflict_have_different_intents():
    assert task_intent_modes("Kể lại một lần bất đồng trong nhóm và mô tả việc cá nhân đã làm") == [Mode.BEHAVIORAL]
    assert task_intent_modes("Thiết kế cơ chế xử lý xung đột phiên bản") == [Mode.DESIGN]


@pytest.mark.parametrize(("task", "expected_mode", "expected_depth"), [
    ("Kiểm tra lại bản sửa lỗi hoạt động như kỳ vọng.", Mode.TECHNICAL_EXPLANATION, 2),
    ("Chẩn đoán sự cố backend với hướng dẫn của kỹ sư.", Mode.DEBUGGING, 3),
    ("Có tiếp xúc với Redis hoặc Kafka.", Mode.TECHNICAL_EXPLANATION, 1),
])
def test_task_intent_distinguishes_technical_work_from_prior_experience(task, expected_mode, expected_depth):
    modes = task_intent_modes(task)
    assert modes == [expected_mode]
    assert explicit_task_depth(task, modes)[0] == expected_depth


def test_diagnosis_only_distinguishes_investigation_from_remediation():
    assert diagnosis_only("Chẩn đoán nguyên nhân truy vấn chậm.")
    assert not diagnosis_only("Chẩn đoán và khắc phục nguyên nhân truy vấn chậm.")
    assert not diagnosis_only("Debug and fix the failing payment flow.")


def test_blueprint_repair_only_resubmits_the_rejected_requirement():
    class Reviewer(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.reviewed = []
            self.generated = []

        def blueprint(self, context):
            self.generated.append(json.loads(context))
            return super().blueprint(context)

        def review_blueprint(self, _, keys):
            self.reviewed.append(keys)
            if len(self.reviewed) == 1:
                return BlueprintReview(rubric_corrections={keys[-1]: "Chấp nhận truy vấn tương đương."})
            return BlueprintReview()

    provider = Reviewer()
    result = BlueprintBuilder(provider).build([skill("first"), skill("second")])
    assert [obj.skill_id for obj in result.objectives] == ["first", "second"]
    assert provider.reviewed == [("first:inferred", "second:inferred"), ("second:inferred",)]
    assert [e["requirement_id"] for e in provider.generated[1]["entries"]] == ["second:inferred"]
    assert provider.generated[1]["entries"][0]["correction"] == "Chấp nhận truy vấn tương đương."
    assert provider.generated[1]["entries"][0]["previous_criteria"]


def test_wrong_coverage_falls_back_to_deterministic_scaffold_without_swapping():
    class WrongCoverageProvider(ScriptedProvider):
        def blueprint(self, context):
            result = super().blueprint(context)
            result[0]["requirement_id"] = "another-batch:inferred"
            return result

    skills = [skill(f"skill-{index}") for index in range(6)]
    bp = BlueprintBuilder(WrongCoverageProvider()).build(skills)
    assert [obj.skill_id for obj in bp.objectives] == [f"skill-{index}" for index in range(6)]


def test_failed_batch_unexpected_error_does_not_return_a_partial_blueprint():
    class FailingProvider(ScriptedProvider):
        def blueprint(self, context):
            if "skill-5" in context:
                raise TimeoutError("Model did not finish this batch")
            return super().blueprint(context)

    with pytest.raises(TimeoutError):
        BlueprintBuilder(FailingProvider()).build([skill(f"skill-{index}") for index in range(6)])


def test_disabled_optional_extension_clears_extension_depth_and_variants():
    class ExtensionProvider(ScriptedProvider):
        def blueprint(self, context):
            result = super().blueprint(context)
            for objective in result:
                objective["extension_depth"] = 3
            return result

    result = BlueprintBuilder(ExtensionProvider(), InterviewPolicy(allow_extension_probes=False)).build([skill()])
    obj = result.objectives[0]
    assert obj.extension_depth is None
    assert all(v.evidence_role != "EXTENSION" for v in obj.criteria[0].variants)
    assert "extension_criterion_ids" not in obj.model_dump()

    enabled = BlueprintBuilder(ExtensionProvider(), InterviewPolicy(allow_extension_probes=True)).build([skill()])
    assert enabled.objectives[0].extension_depth == 3
    assert any(v.evidence_role == "EXTENSION" for v in enabled.objectives[0].criteria[0].variants)
