"""Original JD coverage and minimum evidence through the production blueprint API."""

import json

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.blueprint_scope import (
    assessable_task_outcomes, cache_question_drift, restore_cache_context, source_target,
)
from adaptive_questioning.evidence.models import Blueprint, InterviewSkill, VerificationSources
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from skill_gap.domain.enums import SkillType
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.domain.models import ExtractedJDSkill, JD_DUTIES_SKILL_ID, JDParserOutput, MatchResult
from skill_gap.api.schemas import AnalyzeWithReportResponse
from skill_gap.pipeline.orchestrator import SkillGapOrchestrator
from skill_gap.services.jd_source_coverage import (
    JDSourceAudit, SourceBlockReview, _task_assignments, source_blocks, validate_source_outcomes,
)
from skill_gap.services.resume_segmenter import JobBlockExtraction

SKILL_ID = "incident-response"


def test_api_experience_and_distinguishing_test_results_have_separate_routing():
    from adaptive_questioning.evidence.coding_intent import requests_code, requires_authored_response
    from adaptive_questioning.evidence.planning import explicit_outcome_mode
    experience = "Kinh nghiệm phát triển API với Go, SQL và Redis."
    measurement = "Phân biệt được kết quả chạy thử với số đo production."
    assert assessable_task_outcomes([experience + " " + measurement]) == [experience, measurement]
    assert requests_code(experience)
    assert explicit_outcome_mode(experience, can_code=True) is None
    assert requires_authored_response(experience + " Viết một hàm Go.")


def test_cache_measurement_keeps_the_original_task_and_distinguishes_package_downloads():
    cache = "Duy trì cache Redis cho tồn kho."
    measure = "Giải thích cách đo tính đúng và tải xuống PostgreSQL."
    block, = source_blocks("- " + cache + " " + measure)
    review = SourceBlockReview(start=block.start, kind="TASK", skill_id="postgresql", outcomes=[cache, measure])
    assignments = list(_task_assignments(block, review, {"redis": "Redis", "postgresql": "PostgreSQL"}))
    assert [(b.text, owner.skill_id) for b, owner in assignments] == [(block.text, "redis")]
    expected = [cache, "Giải thích cách đo tính đúng", "tải xuống PostgreSQL."]
    assert assessable_task_outcomes([block.text]) == assessable_task_outcomes([cache, measure]) == expected
    validate_source_outcomes(block.text, expected, check_action_boundaries=False)
    assert source_target(expected[2], [block.text]).startswith("Giải thích cách đo tải truy vấn tới PostgreSQL")
    assert "tải truy vấn tới PostgreSQL" in source_target(measure, [block.text])
    assert source_target(measure, [cache, measure]) == source_target(measure)
    installer = "Đo thời gian tải xuống PostgreSQL và kiểm tra checksum của bộ cài."
    assert source_target(installer, [cache + " " + installer]) == source_target(installer)
    assert cache_question_drift({"at_target": expected[2]}, "Kiểm tra bộ cài thế nào?", [block.text])
    assert cache_question_drift({"at_target": source_target(expected[2], [block.text])}, "Kiểm tra bộ cài thế nào?", [block.text])
    assert not cache_question_drift({"at_target": installer}, "Kiểm tra bộ cài thế nào?", [installer])


def test_java_oop_target_asks_for_an_observable_example():
    quote = "Basic to intermediate knowledge of Java and object-oriented programming (OOP)."
    target = source_target(quote)
    assert target.startswith("Giải thích một khái niệm lập trình hướng đối tượng (OOP) bằng ví dụ Java")
    assert "Có thể chọn" in target


def test_old_split_task_recovers_only_the_verified_parent_passage():
    quote = "Giải thích cách đo tính đúng và tải xuống PostgreSQL."
    first = "Duy trì cache Redis. " + quote
    jd = "- " + first + "\n- " + quote
    skill = InterviewSkill(jd_skill_id="postgresql", required_proficiency=3, job_tasks=[{
        "task_id": "old", "evidence_spans": [quote], "required_level": 3, "source_start": jd.index(quote)}])
    target = source_target(quote)
    blueprint = Blueprint(objectives=[dict(requirement_id="postgresql:old", skill_id="postgresql",
        claim=quote, jd_evidence_spans=[quote], suitable_modes=[dict(mode="TECHNICAL_EXPLANATION")],
        criteria=[dict(description=quote, expected_evidence=target, at_target=target,
                       below_target="Chưa đủ", above_target="Chi tiết")])])
    sources = VerificationSources(jd_document=jd)
    recovered = blueprint.model_copy(deep=True)
    restore_cache_context(recovered, [skill], sources)
    assert recovered.objectives[0].criteria[0].at_target == source_target(quote, [first])
    assert first in recovered.objectives[0].jd_evidence_spans
    skill.job_tasks[0].source_start = jd.rindex(quote)
    restore_cache_context(blueprint, [skill], sources)
    assert blueprint.objectives[0].criteria[0].at_target == target


def test_verified_sql_list_keeps_measuring_and_choosing_an_index_independently_assessable():
    parts = ["Dùng PostgreSQL và SQL để phân tích truy vấn", "chọn index",
             "đo hiệu năng trước/sau bằng EXPLAIN ANALYZE", "tránh lock gây gián đoạn khi chuyển schema."]
    original = ", ".join(parts)
    assert assessable_task_outcomes([original]) == parts
    validate_source_outcomes(original, parts, check_action_boundaries=False)
    format_note = "Có thể có bài SQL trên dữ liệu đơn hàng."
    combined = original + " " + format_note
    assert assessable_task_outcomes([combined]) == [*parts, format_note]
    validate_source_outcomes(combined, [*parts, format_note], check_action_boundaries=False)
    alternative = original.replace("chọn index", "chọn index hoặc phân vùng")
    assert assessable_task_outcomes([alternative]) == [alternative]


DIAGNOSE = "Diagnose the service failure"
CONFIRM = "confirm that service is restored"
BACKUP = "using a backup"
MONITOR = "Monitor service availability"


class SourceAuditClient:
    supports_jd_coverage = DSPyLLMClient.supports_jd_coverage

    def __init__(self, outcomes, *, repair=True, task_quote=DIAGNOSE, parser_task=True):
        self.outcomes = outcomes
        self.repair = repair
        self.task_quote = task_quote
        self.parser_task = parser_task
        self.requests = []
        self.corrections = []

    def complete(self, prompt, schema):
        if schema is JobBlockExtraction:
            return schema(job_blocks=[])
        if schema is JDParserOutput:
            return schema.model_validate({"requirements": [{
                "jd_skill_id": SKILL_ID, "required_level": 3.0, "reasoning": "Incident diagnosis",
                "tasks": [{"required_level": 3.0, "evidence_spans": [self.task_quote]}] if self.parser_task else [],
            }]})
        assert schema is JDSourceAudit
        data = json.loads(prompt.split("Data:\n", 1)[1])
        blocks = data["blocks"]
        self.requests.append([block["text"] for block in blocks])
        self.corrections.append(data["corrections"])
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
    gaps, report = SkillGapOrchestrator(client, AppConfig()).run_pipeline_with_report(
        "", jd, [], [skill], [match],
    )
    result = AnalyzeWithReportResponse(analysis_id="integration", skills=gaps, report=report).model_dump(mode="json")
    return result["skills"]


def review_verdict(outcomes, modes):
    return {"entry": 1, "coverage_ok": True, "correction": "", "criteria": [
        {"criterion": index, "source": quote, "required_depth": 3 if index == 1 else 2,
         "allowed_modes": [mode], "target_ok": True, "anchors_ok": True, "correction": "",
         "conditions": [{"condition": 1, "justified": True, "correction": ""}]}
        for index, (quote, mode) in enumerate(zip(outcomes, modes, strict=True), 1)
    ], "outcomes": [{"outcome": index, "criterion": index, "conditions": [1]}
                    for index in range(1, len(outcomes) + 1)]}


def source_lm(requirement_id, outcomes, modes=None, *, split_minima=False, reviewed_modes=None, verdict=None,
              action="Yêu cầu dùng bản sao lưu"):
    modes = modes or ["DEBUGGING", *(["TECHNICAL_EXPLANATION"] * (len(outcomes) - 1))]
    minimum = {"requirement_id": requirement_id, "depth": 3, "depth_rationale": "Phân tích sự cố.",
               "outcomes": [
                   {"action": action, "evidence": "Phải dùng bản sao lưu.",
                    "source": quote, "modes": [mode]}
                   for quote, mode in zip(outcomes, modes, strict=True)
               ]}
    minima = [{**minimum, "outcomes": [outcome]} for outcome in minimum["outcomes"]] if split_minima else [minimum]
    lm = dspy.utils.DummyLM([
        {"minima": minima},
        {"rubrics": [{"requirement_id": requirement_id, "anchors": [
            {"below_target": f"Chưa thể hiện yêu cầu {index}.",
             "above_target": f"Giải thích căn cứ và kiểm tra trường hợp biên cho yêu cầu {index}."}
            for index in range(1, len(outcomes) + 1)
        ]}]},
        {"entries": [verdict or review_verdict(outcomes, reviewed_modes or modes)]},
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
    lm = source_lm("short-skill:topic", [skill_name], ["TECHNICAL_EXPLANATION"], action=skill_name)

    response = run_blueprint(skill, {skill_name: skill_name}, lm)

    assert response.status_code == 200, response.text
    objective, = Blueprint.model_validate_json(response.content).objectives
    criterion, = objective.criteria
    assert objective.claim == skill_name
    assert objective.jd_evidence_spans == [skill_name]
    assert criterion.at_target == criterion.expected_evidence == source_target(skill_name)


@pytest.mark.parametrize("intro", [
    "We are hiring an intern for a sample scheduling app.",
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
    lm = source_lm("maintenance:assist", [duty], ["CODING"], reviewed_modes=["TECHNICAL_EXPLANATION"])
    response = run_blueprint(skill, {source: source}, lm)

    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    criterion, = objective["criteria"]
    assert objective["claim"] == duty
    assert criterion["at_target"] == source_target(duty)
    assert objective["jd_evidence_spans"] == [source]
    assert [item["mode"] for item in objective["suitable_modes"]] == ["TECHNICAL_EXPLANATION"]


@pytest.mark.parametrize("qualification", [
    "We are looking for knowledge of SQL.",
    "We are hiring an intern who can maintain SQL databases.",
    "Chúng tôi đang tuyển dụng thực tập sinh có kiến thức về SQL.",
])
def test_blueprint_keeps_qualifications_in_hiring_language(qualification):
    outcomes = [qualification, "Assist with maintaining a sample web application."]
    assert assessable_task_outcomes(outcomes) == outcomes


def test_review_cannot_rewrite_exact_source_targets():
    duty = "Test the sample app, fix any defects and record the results."
    modes = ["TECHNICAL_EXPLANATION"]
    skill = {
        "jd_skill_id": "maintenance",
        "required_proficiency": 2,
        "jd_task_coverage": "VERIFIED",
        "job_tasks": [{
            "task_id": "test", "required_level": 2, "level_basis": "INFERRED",
            "evidence_spans": [duty], "source_outcomes": [duty], "source_start": 0,
        }],
    }
    verdict = review_verdict([duty], modes)
    verdict.update(coverage_ok=False, correction="Split the locked criterion into three.", outcomes=[])
    verdict["criteria"][0].update(target_ok=False, conditions=[])
    lm = source_lm("maintenance:test", [duty], modes, verdict=verdict)

    response = run_blueprint(skill, {duty: duty}, lm)

    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    criterion, = objective["criteria"]
    assert "description" not in criterion
    assert criterion["at_target"] == source_target(duty)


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
    assert all("description" not in item for item in criteria)
    assert [item["at_target"] for item in criteria] == [source_target(quote) for quote in outcomes]
    assert all(item["at_target"] == item["expected_evidence"] for item in criteria)
    assert (BACKUP in criteria[1]["at_target"]) == backup_required
    assert all("Phải dùng bản sao lưu" not in item["at_target"] for item in criteria)
    assert len(lm.history) == 3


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
    assert response.status_code == 503
    assert "AI_BLUEPRINT_VALIDATION_EXHAUSTED" in response.headers.values()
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


class RepairingSourceAuditClient(SourceAuditClient):
    def __init__(self, outcomes, rejected, **options):
        super().__init__(outcomes, **options)
        self.rejected = rejected

    def review(self, block):
        review = {"start": block["start"], "kind": "TASK", "skill_id": SKILL_ID, "outcomes": self.outcomes}
        return review | self.rejected if len(self.requests) == 1 else review


def assert_blueprint_covers(skill, task_text, outcomes, *, modes=None, split_minima=False, reviewed_modes=None):
    assert skill["jd_task_coverage"] == "VERIFIED"
    task, = skill["job_tasks"]
    assert task["evidence_spans"] == [task_text]
    assert task["source_outcomes"] == outcomes
    lm = source_lm(f"{skill['jd_skill_id']}:{task['task_id']}", outcomes, modes=modes,
                   split_minima=split_minima, reviewed_modes=reviewed_modes)
    response = run_blueprint(skill, {task_text: task_text}, lm)
    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    assert objective["jd_evidence_spans"] == [task_text]
    assert all("description" not in criterion for criterion in objective["criteria"])
    assert [criterion["at_target"] for criterion in objective["criteria"]] == list(map(source_target, outcomes))
    return objective


@pytest.mark.parametrize(("section", "task", "parser_task"), [
    ("Required qualifications", "Ensure compliance with SOC 2.", False),
    ("Responsibilities", "Quarterly SOC 2 attestation ownership.", False),
    ("Required qualifications", "Quarterly SOC 2 attestation ownership.", True),
])
def test_jd_to_blueprint_repairs_a_misclassified_responsibility(section, task, parser_task):
    client = RepairingSourceAuditClient(
        [task], {"kind": "CONTEXT", "outcomes": []}, task_quote=task, parser_task=parser_task,
    )
    skill = analyze_jd(f"{section}:\n- {task}", client)
    assert client.requests == [[task], [task]]
    assert "Actionable JD block" in next(iter(client.corrections[1].values()))
    assert_blueprint_covers(skill, task, [task], modes=["TECHNICAL_EXPLANATION"])


@pytest.mark.parametrize(("indent", "separate_qualifiers"), [("  ", False), ("  ", True), ("", True)])
def test_jd_to_blueprint_keeps_nested_constraints_and_a_nested_action(indent, separate_qualifiers):
    constrained = f"{DIAGNOSE}:\n{indent}- using the on-call logs\n{indent}- within 30 minutes"
    task = f"{constrained}\n  - {CONFIRM}"
    outcomes = [constrained, CONFIRM]
    rejected = (
        [f"{DIAGNOSE}:", "- using the on-call logs", "- within 30 minutes", CONFIRM]
        if separate_qualifiers else [DIAGNOSE, CONFIRM]
    )
    client = RepairingSourceAuditClient(outcomes, {"outcomes": rejected})
    skill = analyze_jd(f"Responsibilities:\n- {task}", client)
    assert client.requests == [[task], [task]]
    assert_blueprint_covers(skill, task, outcomes)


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


@pytest.mark.parametrize(("returned_skill", "parser_task"), [("Database validation", False), (None, True)])
def test_jd_to_blueprint_resolves_skill_aliases_and_unique_grounded_candidates(returned_skill, parser_task):
    task = "Validate application data using SQL queries"
    client = RepairingSourceAuditClient(
        [task], {}, task_quote=task if parser_task else "SQL databases", parser_task=parser_task,
    )
    client.review = lambda block: {
        "start": block["start"], "kind": "TASK", "skill_id": returned_skill, "outcomes": [task],
    }
    skill, = analyzed_skills(f"Responsibilities:\n- {task}", client, skill_name="Database validation")
    assert skill["jd_skill_id"] == SKILL_ID
    assert_blueprint_covers(skill, task, [task], modes=["TECHNICAL_EXPLANATION"])


def test_unmapped_task_reaches_blueprint_as_a_source_backed_duty():
    task = "Validate application data using SQL queries"
    client = RepairingSourceAuditClient([task], {}, task_quote=DIAGNOSE, parser_task=False)
    client.review = lambda block: {
        "start": block["start"], "kind": "TASK", "skill_id": None, "outcomes": [task],
    }
    original, duties = analyzed_skills(f"Responsibilities:\n- {task}", client)
    assert original["job_tasks"] == []
    assert duties["jd_skill_id"] == JD_DUTIES_SKILL_ID
    assert_blueprint_covers(duties, task, [task], modes=["TECHNICAL_EXPLANATION"])


def test_jd_to_blueprint_recovers_labeled_children_with_six_source_outcomes():
    title = "Service Reliability"
    outcomes = [
        f"{title}\n  - Failure analysis: Diagnose the service failure",
        "confirm that service is restored",
        "Operational follow-up: Monitor service availability",
        "report outage duration",
        "Documentation: Document the recovery in the ticket or the incident log",
        "verify that alerts reach the on-call team within 30 minutes.",
    ]
    task = f"{outcomes[0]} and {outcomes[1]};\n  - {outcomes[2]} and {outcomes[3]};\n  - {outcomes[4]} and {outcomes[5]}"
    client = RepairingSourceAuditClient(outcomes, {}, task_quote=DIAGNOSE)
    client.review = lambda block: {
        "start": block["start"], "kind": "TASK", "skill_id": SKILL_ID,
        "outcomes": [DIAGNOSE, MONITOR, "Document the recovery in the ticket or the incident log"],
    }
    skill = analyze_jd(f"Responsibilities:\n- {task}", client)
    assert client.requests == [[task], [task]]
    modes = ["DEBUGGING", "DEBUGGING", *["TECHNICAL_EXPLANATION"] * 4]
    reviewed = ["DEBUGGING", *["TECHNICAL_EXPLANATION"] * 5]
    objective = assert_blueprint_covers(skill, task, outcomes, modes=modes, split_minima=True, reviewed_modes=reviewed)
    assert objective["suitable_modes"] == [
        {"mode": "DEBUGGING", "criterion_indices": [0]},
        {"mode": "TECHNICAL_EXPLANATION", "criterion_indices": [1, 2, 3, 4, 5]},
    ]
