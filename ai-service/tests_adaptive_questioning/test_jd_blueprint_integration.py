"""Stage 1 JD source coverage -> Stage 2 2-pass Calibrated V1 blueprint integration."""
import json

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.models import Blueprint
from adaptive_questioning.evidence.planning import source_target
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.api.schemas import AnalyzeWithReportResponse
from skill_gap.domain.enums import SkillType
from skill_gap.domain.models import ExtractedJDSkill, JD_DUTIES_SKILL_ID, MatchResult
from skill_gap.graph.workflow import SkillGapWorkflow
from skill_gap.services.jd_source_coverage import (
    JDSourceAudit,
    SourceBlockReview,
    _task_assignments,
    source_blocks,
    validate_source_outcomes,
)
from skill_gap.services.resume_segmenter import JobBlockExtraction

SKILL_ID = "incident-response"
DIAGNOSE = "Diagnose the service failure"
CONFIRM = "confirm that service is restored"
BACKUP = "using a backup"
MONITOR = "Monitor service availability"


class SourceAuditClient:
    supports_jd_coverage = DSPyLLMClient.supports_jd_coverage

    def __init__(self, outcomes, *, repair=True, task_quote=DIAGNOSE):
        self.outcomes = outcomes
        self.repair = repair
        self.task_quote = task_quote
        self.requests = []
        self.corrections = []

    def complete(self, prompt, schema):
        if schema is JobBlockExtraction:
            return schema(job_blocks=[])
        assert schema is JDSourceAudit
        data = json.loads(prompt.split("Data:\n", 1)[1])
        blocks = data["blocks"]
        self.requests.append([block["text"] for block in blocks])
        self.corrections.append(data["corrections"])
        return JDSourceAudit.model_validate({"blocks": [self.review(block) for block in blocks]})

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
    client = SourceAuditClient(outcomes, repair=repair)
    return jd, task_text, client.requests, analyze_jd(jd, client)


def analyze_jd(jd, client):
    public, = analyzed_skills(jd, client)
    return public


def analyzed_skills(jd, client, *, skill_name="Incident response"):
    skill = ExtractedJDSkill(
        skill_id=SKILL_ID, skill_name=skill_name, type=SkillType.EXPLICIT, confidence=1,
        evidence_spans=[client.task_quote],
    )
    match = MatchResult(jd_skill_id=SKILL_ID, w_j=1, matched_cv_skill_id="none", soft_match=0)
    gaps, report = SkillGapWorkflow(client, AppConfig()).run_pipeline_with_report(
        "", jd, [], [skill], [match],
    )
    result = AnalyzeWithReportResponse(analysis_id="integration", skills=gaps, report=report).model_dump(mode="json")
    return result["skills"]


def calibrated_blueprint_lm(requirement_id, outcomes, modes=None, *, reviewed_modes=None):
    modes = modes or ["DEBUGGING", *(["TECHNICAL_EXPLANATION"] * (len(outcomes) - 1))]
    rev_modes = reviewed_modes or modes
    draft = {
        "requirement_id": requirement_id,
        "target_depth": 3 if modes[0] == "DEBUGGING" else 2,
        "depth_rationale": "Đánh giá theo yêu cầu JD.",
        "extension_depth": None,
        "source_excerpt": outcomes[0],
        "criteria": [
            {
                "below_target": f"Chưa thể hiện yêu cầu {index}.",
                "at_target": source_target(quote),
                "above_target": f"Giải thích căn cứ và trường hợp biên cho yêu cầu {index}.",
                "task_features": "Dữ kiện thực tế theo JD.",
                "essential": True,
            }
            for index, quote in enumerate(outcomes, 1)
        ],
        "suitable_modes": [
            {"mode": mode, "criterion_indices": [i for i, m in enumerate(modes) if m == mode]}
            for mode in dict.fromkeys(modes)
        ],
        "estimated_seconds": 150,
    }
    review = {
        "requirement_id": requirement_id,
        "verdict": "ALIGNED",
        "rubric_correction": "",
        "depth": draft["target_depth"],
        "criteria_modes": [
            {"criterion": index, "modes": [mode]}
            for index, mode in enumerate(rev_modes, 1)
        ],
    }
    lm = dspy.utils.DummyLM([{"objectives": [draft]}, {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    return lm


def run_blueprint(skill, jd_sources, lm):
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(DSPyAssessmentProvider(lm=lm, compiled_dir=None))
    with TestClient(app) as client:
        return client.post("/api/v2/interview/blueprint", json={
            "skills": [skill], "verification_sources": {"jd": jd_sources},
        })


@pytest.mark.parametrize("skill_name", ["S3", "R", "C#", "C++"])
def test_blueprint_preserves_short_skill_as_a_verified_jd_outcome(skill_name):
    skill = {
        "jd_skill_id": "short-skill",
        "jd_skill_name": skill_name,
        "required_proficiency": 2,
        "jd_task_coverage": "VERIFIED",
        "job_tasks": [{
            "task_id": "topic", "required_level": 2, "level_basis": "INFERRED",
            "evidence_spans": [skill_name], "source_outcomes": [skill_name], "source_start": 0,
        }],
    }
    lm = calibrated_blueprint_lm("short-skill:topic", [skill_name], ["TECHNICAL_EXPLANATION"])
    response = run_blueprint(skill, {skill_name: skill_name}, lm)

    assert response.status_code == 200, response.text
    objective, = Blueprint.model_validate_json(response.content).objectives
    criterion, = objective.criteria
    assert objective.claim == skill_name
    assert objective.jd_evidence_spans == [skill_name]
    assert criterion.at_target == criterion.expected_evidence == source_target(skill_name)


@pytest.mark.parametrize("intro", [
    "We are looking for an intern for a sample scheduling app.",
    "Chúng tôi đang tìm kiếm thực tập sinh cho ứng dụng đặt lịch.",
])
def test_blueprint_skips_stored_hiring_intro_and_grounds_unsupported_coding_mode(intro):
    duty = "Assist with maintaining the application's features under guidance."
    source = f"{intro} {duty}"
    skill = {
        "jd_skill_id": "maintenance",
        "required_proficiency": 2,
        "jd_task_coverage": "VERIFIED",
        "job_tasks": [{
            "task_id": "assist", "required_level": 2, "level_basis": "INFERRED",
            "evidence_spans": [source], "source_outcomes": [intro, duty], "source_start": 0,
        }],
    }
    lm = calibrated_blueprint_lm("maintenance:assist", [duty], ["CODING"], reviewed_modes=["TECHNICAL_EXPLANATION"])
    response = run_blueprint(skill, {source: source}, lm)

    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    criterion, = objective["criteria"]
    assert criterion["at_target"] == source_target(duty)
    assert objective["jd_evidence_spans"] == [source]
    assert [item["mode"] for item in objective["suitable_modes"]] == ["TECHNICAL_EXPLANATION"]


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

    lm = calibrated_blueprint_lm(f"{SKILL_ID}:{task['task_id']}", outcomes)
    response = run_blueprint(skill, {task_text: task_text}, lm)
    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    criteria = objective["criteria"]
    assert all("description" not in item for item in criteria)
    assert [item["at_target"] for item in criteria] == [source_target(quote) for quote in outcomes]
    assert all(item["at_target"] == item["expected_evidence"] for item in criteria)
    assert (BACKUP in criteria[1]["at_target"]) == backup_required
    assert len(lm.history) == 2


def test_unresolved_jd_task_does_not_turn_into_a_generic_blueprint():
    class OmittingClient(SourceAuditClient):
        def complete(self, prompt, schema):
            result = super().complete(prompt, schema)
            if schema is JDSourceAudit:
                return result.model_copy(update={"blocks": [block for block in result.blocks if block.kind == "TASK"]})
            return result

    unclassified = "Ownership of service reliability."
    client = OmittingClient([MONITOR], task_quote=MONITOR)
    skill = analyze_jd(f"{unclassified}\n- {MONITOR}", client)
    assert client.requests == [[unclassified, MONITOR], [unclassified]]
    assert skill["jd_task_coverage"] == "INCOMPLETE"
    verified, = skill["job_tasks"]
    assert verified["source_outcomes"] == [MONITOR]
    lm = dspy.utils.DummyLM([])
    response = run_blueprint(skill, {}, lm)
    assert response.status_code == 422
    assert "Chưa xác minh đủ nhiệm vụ" in response.json()["detail"]
    assert not lm.history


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


class RepairingSourceAuditClient(SourceAuditClient):
    def __init__(self, outcomes, rejected, **options):
        super().__init__(outcomes, **options)
        self.rejected = rejected

    def review(self, block):
        review = {"start": block["start"], "kind": "TASK", "skill_id": SKILL_ID, "outcomes": self.outcomes}
        return review | self.rejected if len(self.requests) == 1 else review


def assert_blueprint_covers(skill, task_text, outcomes, *, modes=None, reviewed_modes=None):
    assert skill["jd_task_coverage"] == "VERIFIED"
    task, = skill["job_tasks"]
    assert task["evidence_spans"] == [task_text]
    assert task["source_outcomes"] == outcomes
    lm = calibrated_blueprint_lm(f"{skill['jd_skill_id']}:{task['task_id']}", outcomes, modes=modes, reviewed_modes=reviewed_modes)
    response = run_blueprint(skill, {task_text: task_text}, lm)
    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    assert objective["jd_evidence_spans"] == [task_text]
    assert all("description" not in criterion for criterion in objective["criteria"])
    assert [criterion["at_target"] for criterion in objective["criteria"]] == list(map(source_target, outcomes))
    return objective


@pytest.mark.parametrize(("section", "task"), [
    ("Requirements", "Ensure compliance with SOC 2."),
    ("Responsibilities", "Quarterly SOC 2 attestation ownership."),
])
def test_jd_to_blueprint_repairs_a_misclassified_responsibility(section, task):
    client = RepairingSourceAuditClient([task], {"kind": "CONTEXT", "outcomes": []}, task_quote=task)
    skill = analyze_jd(f"{section}:\n- {task}", client)
    assert client.requests == [[task], [task]]
    assert "Actionable JD block" in next(iter(client.corrections[1].values()))
    assert_blueprint_covers(skill, task, [task], modes=["TECHNICAL_EXPLANATION"])


def test_jd_to_blueprint_covers_more_than_five_actions_and_preserves_alternatives():
    outcomes = [
        DIAGNOSE, CONFIRM, MONITOR, "Report outage duration",
        "Document the recovery in the ticket or the incident log", "Verify that alerts reach the on-call team",
    ]
    task = f"{'; '.join(outcomes[:-1])} and {outcomes[-1]}"
    client = RepairingSourceAuditClient(outcomes, {"outcomes": [task]})
    skill = analyze_jd(f"Responsibilities:\n- {task}", client)
    assert client.requests == [[task], [task]]
    assert "independently stated action" in next(iter(client.corrections[1].values()))
    assert_blueprint_covers(skill, task, outcomes)


def test_source_outcomes_separate_design_and_testing_and_keep_shared_objects():
    tasks = ["Design APIs", "write integration tests"]
    source = " and ".join(tasks)
    with pytest.raises(ValueError, match="independently stated action"):
        validate_source_outcomes(source, [source])
    validate_source_outcomes(source, tasks)
    shared_object = "Design, review, and maintain APIs"
    validate_source_outcomes(shared_object, [shared_object])
    examples = "Define the testing process, including instruction files, reusable prompts and review gates."
    validate_source_outcomes(examples, [examples])
    with pytest.raises(ValueError, match="including"):
        validate_source_outcomes(examples, [examples.split(" and ")[0], "review gates."])
    plans = "Review requirements and write clear test cases and test plans."
    validate_source_outcomes(plans, ["Review requirements", "write clear test cases and test plans."])
    with pytest.raises(ValueError, match="coordinated objects"):
        validate_source_outcomes(plans, ["Review requirements", "write clear test cases", "test plans."])


def test_unmapped_task_reaches_blueprint_as_a_source_backed_duty():
    task = "Validate application data using SQL queries"
    client = RepairingSourceAuditClient([task], {}, task_quote=DIAGNOSE)
    client.review = lambda block: {
        "start": block["start"], "kind": "TASK", "skill_id": None, "outcomes": [task],
    }
    original, duties = analyzed_skills(f"Responsibilities:\n- {task}", client)
    assert original["job_tasks"] == []
    assert duties["jd_skill_id"] == JD_DUTIES_SKILL_ID
    assert_blueprint_covers(duties, task, [task], modes=["TECHNICAL_EXPLANATION"])


@pytest.mark.parametrize("source", ["verified", "unrelated", "missing"])
def test_start_reuses_only_grounded_published_tasks(source):
    from test_evidence_workflow import ScriptedProvider

    outcomes = [DIAGNOSE, CONFIRM]
    jd, text, _, skill = parse_jd(outcomes)
    task, = skill["job_tasks"]
    lm = calibrated_blueprint_lm(f"{SKILL_ID}:{task['task_id']}", outcomes)
    published = run_blueprint(skill, {text: text}, lm)
    assert published.status_code == 200
    payload = {
        "session_id": "published-verified",
        "skills": [skill],
        "blueprint": published.json(),
        "blueprint_revision": 1,
    }
    if source == "verified":
        payload["verification_sources"] = {"jd": {text: text}, "jd_document": jd}
    elif source == "unrelated":
        payload["verification_sources"] = {"jd_document": "Different responsibilities."}

    app = FastAPI()
    app.include_router(router)
    provider = ScriptedProvider()
    provider.blueprint = lambda _: pytest.fail("A published blueprint must be reused")
    app.state.evidence_workflow = EvidenceWorkflow(provider)
    with TestClient(app) as client:
        response = client.post("/api/v2/interview/start", json=payload)
    if source == "verified":
        assert response.status_code == 200, response.text
        turn = response.json()["snapshot"]["pending_turn"]
        assert turn["objective_id"] == published.json()["objectives"][0]["objective_id"]
    else:
        assert response.status_code == 422
        assert provider.question_number == 0
