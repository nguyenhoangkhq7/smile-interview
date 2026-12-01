"""Large CV/JD profiles must not require one oversized model response."""
import json
from threading import Barrier, Lock

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.models import Mode
from adaptive_questioning.evidence.planning import BlueprintBuilder, requirements_for, task_intent_modes
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import BlueprintSignature, DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, skill


def test_dspy_blueprint_draft_omits_fields_owned_by_the_builder():
    description = "Optimize SQL queries"
    skills = [skill(job_tasks=[{
        "task_id": "optimize", "description": description, "required_level": 3,
        "requirement_kind": "OPTIONAL", "level_basis": "EXPLICIT", "evidence_spans": [description],
    }])]
    requirements = requirements_for(skills)
    draft = ScriptedProvider().blueprint(json.dumps({"requirements": requirements})).model_dump(mode="json")
    lm = dspy.utils.DummyLM([{"blueprint": draft}, {"corrections": []}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    objective = BlueprintBuilder(provider).build(skills).objectives[0]

    schema = BlueprintSignature.output_fields["blueprint"].annotation.model_json_schema()
    assert {"objective_id", "claim", "inferred", "requirement_kind",
            "jd_evidence_spans", "extension_criterion_ids", "rubric_version"}.isdisjoint(
        schema["$defs"]["ObjectiveDraft"]["properties"]
    )
    assert "required_proficiency" not in objective.model_dump()
    assert "rationale" not in schema["$defs"]["SuitableMode"]["properties"]
    assert "criterion_id" not in schema["$defs"]["CriterionDraft"]["properties"]
    assert objective.claim == description
    assert objective.requirement_kind == "OPTIONAL"
    assert {"inferred", "extension_criterion_ids", "rubric_version"}.isdisjoint(objective.model_dump())
    assert objective.jd_evidence_spans == [description]
    assert objective.criteria[0].criterion_id == f"{objective.objective_id}:c1"


def test_large_profile_prepares_all_requirements_in_bounded_parallel_calls():
    class RecordingProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.calls = []
            self.lock = Lock()
            self.first_wave = Barrier(3)

        def blueprint(self, context):
            with self.lock:
                self.calls.append(json.loads(context)["requirements"])
                first_wave = len(self.calls) <= 3
            if first_wave:
                self.first_wave.wait(timeout=5)
            return super().blueprint(context)

    skills = [skill(f"skill-{index}") for index in range(36)]
    provider = RecordingProvider()
    result = BlueprintBuilder(provider).build(skills)
    expected = requirements_for(skills)
    assert [objective.requirement_id for objective in result.objectives] == list(expected)
    assert len({objective.objective_id for objective in result.objectives}) == 36
    assert max(len(call) for call in provider.calls) <= 4
    assert sum(len(call) for call in provider.calls) == len(expected)
    assert all("requirement_id" not in requirement and "has_task" not in requirement
               for call in provider.calls for requirement in call.values())
    assert {objective.skill_id for objective in result.objectives} == {item.jd_skill_id for item in skills}


def test_past_story_and_technical_conflict_have_different_intents():
    assert task_intent_modes("Kể lại một lần bất đồng trong nhóm và mô tả việc cá nhân đã làm") == [
        Mode.BEHAVIORAL,
    ]
    assert task_intent_modes("Thiết kế cơ chế xử lý xung đột phiên bản") == [Mode.DESIGN]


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
            return {keys[-1]: "Chấp nhận truy vấn tương đương."} if len(self.reviewed) == 1 else {}

    provider = Reviewer()
    result = BlueprintBuilder(provider).build([skill("first"), skill("second")])
    assert [obj.skill_id for obj in result.objectives] == ["first", "second"]
    assert provider.reviewed == [("first:inferred", "second:inferred"), ("second:inferred",)]
    assert list(provider.generated[1]["requirements"]) == ["second:inferred"]
    assert "second:inferred" in provider.generated[1]["rubric_corrections"]


@pytest.mark.parametrize("corrected", [True, False])
def test_blueprint_endpoint_recovers_from_ungrounded_depth_quote(corrected):
    description = "Work with relational databases like PostgreSQL or MySQL"
    source = "Working knowledge of relational databases (PostgreSQL or MySQL) and RESTful API design."
    skills = [skill("unit-tests"), skill("relational-databases", job_tasks=[{
        "task_id": "database", "description": description, "required_level": 2.5,
        "level_basis": "EXPLICIT", "evidence_spans": [source],
    }])]
    key = "relational-databases:database"

    class DepthProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.generated = []
            self.reviewed = []

        def blueprint(self, context):
            self.generated.append(json.loads(context))
            draft = super().blueprint(context)
            for item in draft.objectives:
                if item.requirement_id == key:
                    item.target_depth = 3
                    item.extension_depth = 4
                    item.depth_basis = "TASK_INTERPRETATION"
                    item.depth_rationale = "Assess practical relational database skills."
                    item.depth_evidence_spans = [
                        "relational databases (PostgreSQL or MySQL)" if corrected and len(self.generated) == 2
                        else "Working with PostgreSQL/MySQL databases"
                    ]
            return draft

        def review_blueprint(self, context, keys):
            self.reviewed.append(keys)
            return {}

    provider = DepthProvider()
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(provider)
    with TestClient(app) as client:
        response = client.post("/api/v2/interview/blueprint", json={
            "skills": [item.model_dump(mode="json") for item in skills],
        })

    assert response.status_code == 200
    assert provider.reviewed == [("unit-tests:inferred",), (key,)]
    retry = provider.generated[1]
    assert list(retry["requirements"]) == [key]
    assert "verbatim" in retry["rubric_corrections"][key]
    assert retry["requirements"][key]["jd_evidence_spans"] == [source]
    unit_tests, database = response.json()["objectives"]
    assert unit_tests["skill_id"] == "unit-tests"
    assert database["jd_evidence_spans"] == [source]
    if corrected:
        assert database["target_depth"] == 3
        assert database["extension_depth"] == 4
        assert database["depth_evidence_spans"] == ["relational databases (PostgreSQL or MySQL)"]
    else:
        assert database["target_depth"] == 2
        assert database["extension_depth"] is None
        assert database["depth_basis"] == "CONFIGURED_FALLBACK"
        assert database["depth_evidence_spans"] == []


def test_open_draft_rubric_keeps_only_the_two_jd_outcomes():
    class UnusedProvider(ScriptedProvider):
        def blueprint(self, _):
            pytest.fail("Recognized outcome-based design should not need a blueprint model call")

    description = ("Thiết kế cách lưu nháp để khôi phục khi đổi thiết bị và phân tích đánh đổi "
                   "giữa lưu trên thiết bị với lưu trên máy chủ.")
    skills = [skill("design", job_tasks=[{
        "description": description, "evidence_spans": [description], "required_level": 4,
    }])]
    objective, = BlueprintBuilder(UnusedProvider()).build(skills).objectives
    assert objective.target_depth == 4 and objective.claim == description
    assert objective.jd_evidence_spans == [description]
    assert len(objective.criteria) == 2
    assert all(criterion.essential for criterion in objective.criteria)
    assert all(criterion.expected_evidence == criterion.at_target for criterion in objective.criteria)
    assert all("tài khoản" not in criterion.at_target for criterion in objective.criteria)


def test_async_filter_rubric_does_not_add_a_behavioral_or_repair_requirement():
    description = "Chẩn đoán vì sao bộ lọc hiển thị mục đã bỏ chọn sau khi nhận dữ liệu bất đồng bộ."
    skills = [skill("javascript", job_tasks=[{
        "description": description, "evidence_spans": [description], "required_level": 3,
    }])]
    objective, = BlueprintBuilder(ScriptedProvider()).build(skills).objectives
    criterion, = objective.criteria
    assert [item.mode for item in objective.suitable_modes] == ["DEBUGGING"]
    assert objective.target_depth == 3 and criterion.expected_evidence == criterion.at_target
    assert "thao tác gây hiển thị sai" in criterion.at_target


def test_batch_cannot_swap_coverage_with_another_batch():
    class WrongCoverageProvider(ScriptedProvider):
        def blueprint(self, context):
            result = super().blueprint(context)
            result.objectives[0].requirement_id = "another-batch:inferred"
            return result

    with pytest.raises(ValueError, match="every requirement exactly once"):
        BlueprintBuilder(WrongCoverageProvider()).build([skill(f"skill-{index}") for index in range(8)])


def test_failed_batch_does_not_return_a_partial_blueprint():
    class FailingProvider(ScriptedProvider):
        def blueprint(self, context):
            if "skill-5" in context:
                raise TimeoutError("Model did not finish this batch")
            return super().blueprint(context)

    with pytest.raises(TimeoutError):
        BlueprintBuilder(FailingProvider()).build([skill(f"skill-{index}") for index in range(8)])


def test_disabled_optional_extension_cannot_block_interview_preparation():
    class ExtensionProvider(ScriptedProvider):
        def blueprint(self, context):
            result = super().blueprint(context)
            for objective in result.objectives:
                objective.target_depth = 1
                objective.extension_depth = 2
            return result

    result = BlueprintBuilder(ExtensionProvider(), InterviewPolicy(allow_extension_probes=False)).build([skill()])
    assert result.objectives[0].target_depth == 2
    assert result.objectives[0].extension_depth is None
    assert "extension_criterion_ids" not in result.objectives[0].model_dump()
    with pytest.raises(ValueError, match="Extension depth"):
        BlueprintBuilder(ExtensionProvider(), InterviewPolicy(allow_extension_probes=True)).build([skill()])
