"""Original JD coverage and minimum evidence through the production blueprint API."""

import json

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.blueprint_scope import source_target
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from skill_gap.domain.enums import SkillType
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.domain.models import ExtractedJDSkill, JDParserOutput, MatchResult
from skill_gap.api.schemas import AnalyzeWithReportResponse
from skill_gap.pipeline.orchestrator import SkillGapOrchestrator
from skill_gap.services.jd_source_coverage import JDSourceAudit, source_blocks, validate_source_outcomes
from skill_gap.services.resume_segmenter import JobBlockExtraction

SKILL_ID = "incident-response"
DIAGNOSE = "Diagnose the service failure"
CONFIRM = "confirm that service is restored"
BACKUP = "using a backup"
MONITOR = "Monitor service availability"


class SourceAuditClient:
    supports_jd_coverage = True

    def __init__(self, outcomes, *, repair=True):
        self.outcomes = outcomes
        self.repair = repair
        self.requests = []

    def complete(self, prompt, schema):
        if schema is JobBlockExtraction:
            return schema(job_blocks=[])
        if schema is JDParserOutput:
            return schema.model_validate({"requirements": [{
                "jd_skill_id": SKILL_ID, "required_level": 3.0, "reasoning": "Incident diagnosis",
                "tasks": [{"required_level": 3.0, "evidence_spans": [DIAGNOSE]}],
            }]})
        assert schema is JDSourceAudit
        blocks = json.loads(prompt.split("Data:\n", 1)[1])["blocks"]
        self.requests.append([block["text"] for block in blocks])
        lm = dspy.utils.DummyLM([{"result": {"blocks": [self.review(block) for block in blocks]}}])
        lm.adapter = dspy.JSONAdapter()
        adapter = object.__new__(DSPyLLMClient)
        adapter.fallback_client = None
        return adapter._complete_once(prompt, schema, lm=lm)

    def review(self, block):
        if block["text"].startswith(DIAGNOSE):
            outcomes = self.outcomes if self.repair and len(self.requests) > 1 else [DIAGNOSE]
            return {"start": block["start"], "kind": "TASK", "skill_id": SKILL_ID, "outcomes": outcomes}
        if block["text"] == MONITOR:
            return {"start": block["start"], "kind": "TASK", "skill_id": SKILL_ID, "outcomes": [MONITOR]}
        return {"start": block["start"], "kind": "CONTEXT"}


def parse_jd(outcomes, *, repair=True, other_task=None):
    task_text = f"{outcomes[0]} and {outcomes[1]}"
    jd = f"Example Company\n\nResponsibilities:\n- {task_text}"
    if other_task:
        jd += f"\n- {other_task}"
    skill = ExtractedJDSkill(skill_id=SKILL_ID, type=SkillType.EXPLICIT, confidence=1, evidence_spans=[DIAGNOSE])
    client = SourceAuditClient(outcomes, repair=repair)
    match = MatchResult(jd_skill_id=SKILL_ID, w_j=1, matched_cv_skill_id="none", soft_match=0)
    gaps, report = SkillGapOrchestrator(client, AppConfig()).run_pipeline_with_report(
        "", jd, [], [skill], [match],
    )
    result = AnalyzeWithReportResponse(analysis_id="integration", skills=gaps, report=report).model_dump(mode="json")
    public, = result["skills"]
    return jd, task_text, client.requests, public


def review_verdict(outcomes):
    modes = ["DEBUGGING", "TECHNICAL_EXPLANATION"]
    return {"entry": 1, "coverage_ok": True, "correction": "", "criteria": [
        {"criterion": index, "source": quote, "required_depth": 3 if index == 1 else 2,
         "allowed_modes": [mode], "target_ok": True, "anchors_ok": True, "correction": "",
         "conditions": [{"condition": 1, "justified": True, "correction": ""}]}
        for index, (quote, mode) in enumerate(zip(outcomes, modes, strict=True), 1)
    ], "outcomes": [{"outcome": index, "criterion": index, "conditions": [1]}
                    for index in range(1, len(outcomes) + 1)]}


def source_lm(requirement_id, outcomes):
    modes = ["DEBUGGING", "TECHNICAL_EXPLANATION"]
    targets = [source_target(quote) for quote in outcomes]
    lm = dspy.utils.DummyLM([
        {"minima": [{"requirement_id": requirement_id, "depth": 3, "depth_rationale": "Phân tích sự cố.",
                     "outcomes": [
                         {"action": "Yêu cầu dùng bản sao lưu", "evidence": "Phải dùng bản sao lưu.",
                          "source": quote, "modes": [mode]}
                         for quote, mode in zip(outcomes, modes, strict=True)]}]},
        {"rubrics": [{"requirement_id": requirement_id, "anchors": [
            {"below_target": "Chưa xác định nguyên nhân.", "above_target": "So sánh căn cứ."},
            {"below_target": "Chưa xác nhận đã khôi phục.", "above_target": "Xác nhận thêm một trường hợp biên."},
        ]}]},
        {"entries": [{"entry": 1, "criteria": [
            {"criterion": index, "target_segments": [target], "evidence_segments": []}
            for index, target in enumerate(targets, 1)
        ]}]},
        {"entries": [review_verdict(outcomes)]},
    ])
    lm.adapter = dspy.JSONAdapter()
    return lm


def run_blueprint(skill, jd_sources, lm):
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(DSPyAssessmentProvider(lm=lm))
    with TestClient(app) as client:
        return client.post("/api/v2/interview/blueprint", json={
            "skills": [skill], "verification_sources": {"jd": jd_sources},
        })


@pytest.mark.parametrize("backup_required", [False, True])
def test_jd_to_blueprint_keeps_both_outcomes_and_only_jd_conditions(backup_required):
    outcomes = [DIAGNOSE, CONFIRM if not backup_required else f"{CONFIRM} {BACKUP}"]
    jd, task_text, requests, skill = parse_jd(outcomes)
    assert requests == [["Example Company", task_text], [task_text]]
    assert skill["jd_task_coverage"] == "VERIFIED"
    task, = skill["job_tasks"]
    assert task["evidence_spans"] == [task_text]
    assert task["source_outcomes"] == outcomes
    assert task["source_start"] == jd.index(task_text)
    assert task["requirement_kind"] == "REQUIRED"

    lm = source_lm(f"{SKILL_ID}:{task['task_id']}", outcomes)
    response = run_blueprint(skill, {task_text: task_text}, lm)
    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    criteria = objective["criteria"]
    assert [item["description"] for item in criteria] == outcomes
    assert [item["at_target"] for item in criteria] == [source_target(quote) for quote in outcomes]
    assert all(item["at_target"] == item["expected_evidence"] for item in criteria)
    assert (BACKUP in criteria[1]["at_target"]) == backup_required
    assert all("Phải dùng bản sao lưu" not in item["at_target"] for item in criteria)
    assert len(lm.history) == 4


def test_unresolved_jd_task_does_not_turn_into_a_generic_blueprint():
    _, task_text, requests, skill = parse_jd([DIAGNOSE, CONFIRM], repair=False, other_task=MONITOR)
    assert requests == [["Example Company", task_text, MONITOR], [task_text]]
    assert skill["jd_task_coverage"] == "INCOMPLETE"
    verified, = skill["job_tasks"]
    assert verified["source_outcomes"] == [MONITOR]
    lm = dspy.utils.DummyLM([])
    response = run_blueprint(skill, {}, lm)
    assert response.status_code == 422
    assert "Chưa xác minh đủ nhiệm vụ" in response.json()["detail"]
    assert not lm.history


def test_blueprint_rejects_a_minimum_that_omits_a_verified_outcome():
    _, task_text, _, skill = parse_jd([DIAGNOSE, CONFIRM])
    requirement_id = f"{SKILL_ID}:{skill['job_tasks'][0]['task_id']}"
    incomplete = {"minima": [{
        "requirement_id": requirement_id, "depth": 3, "depth_rationale": "Phân tích sự cố.",
        "outcomes": [{"action": "Chẩn đoán sự cố", "evidence": "Tìm nguyên nhân",
                      "source": DIAGNOSE, "modes": ["DEBUGGING"]}],
    }]}
    lm = dspy.utils.DummyLM([incomplete] * 3)
    lm.adapter = dspy.JSONAdapter()
    response = run_blueprint(skill, {task_text: task_text}, lm)
    assert response.status_code == 422
    assert "rubric did not match" in response.json()["detail"]
    assert len(lm.history) == 3
    assert all("minima" in str(item["messages"][0]) for item in lm.history)


def test_rejects_unverified_task_source_before_calling_blueprint_model():
    _, _, _, skill = parse_jd([DIAGNOSE, CONFIRM])
    lm = dspy.utils.DummyLM([])
    response = run_blueprint(skill, {}, lm)
    assert response.status_code == 422
    assert "original JD" in response.json()["detail"]
    assert not lm.history


@pytest.mark.parametrize("outcomes", [
    ["Use PostgreSQL", "MySQL"],
    ["Use PostgreSQL", "or MySQL"],
    ["Use PostgreSQL or", "MySQL"],
])
def test_or_cannot_become_multiple_mandatory_outcomes(outcomes):
    source = "Use PostgreSQL or MySQL"
    validate_source_outcomes(source, [source])
    with pytest.raises(ValueError):
        validate_source_outcomes(source, outcomes)


def test_independent_actions_cannot_be_merged_into_one_source_outcome():
    source = f"{DIAGNOSE} and {CONFIRM}"
    with pytest.raises(ValueError, match="independently stated action"):
        validate_source_outcomes(source, [source])
    validate_source_outcomes(source, [DIAGNOSE, CONFIRM])


def test_line_wrap_preserves_an_action_and_its_optional_section():
    task = f"{DIAGNOSE}\nand {CONFIRM}"
    jd = f"Preferred qualifications:\n- {task}"
    block, = source_blocks(jd)
    assert block.text == task and block.start == jd.index(task)
    assert block.kind == "OPTIONAL"
    validate_source_outcomes(block.text, [DIAGNOSE, CONFIRM])
