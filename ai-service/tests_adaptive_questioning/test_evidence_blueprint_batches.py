"""Large CV/JD profiles must not require one oversized model response."""
import json
from threading import Barrier, Lock

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.blueprint_review import RequirementReview, review_feedback
from adaptive_questioning.evidence.errors import BlueprintUnavailableError
from adaptive_questioning.evidence.blueprint_scope import RequirementConditions, attach_thresholds, threshold_input
from adaptive_questioning.evidence.models import BlueprintReview, Mode, TaskMinimum, VerificationSources
from adaptive_questioning.evidence.planning import (
    BlueprintBuilder, asks_for_remediation, explicit_task_depth, explicit_task_outcomes, requirements_for,
    task_intent_modes,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import BlueprintSignature, DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, skill


def criterion_verdict(source, **overrides):
    return {
        "criterion": 1, "source": source, "required_depth": 2, "allowed_modes": ["TECHNICAL_EXPLANATION"],
        "target_ok": True, "anchors_ok": True, "correction": "", "conditions": [],
    } | overrides


def threshold_response(*targets):
    return {"entries": [{"entry": 1, "criteria": [
        {"criterion": index, "target_segments": [text], "evidence_segments": []}
        for index, text in enumerate(targets, 1)
    ]}]}


def supported_condition(index=1):
    return {"condition": index, "justified": True, "correction": ""}


def test_skill_list_with_api_context_drafts_one_grounded_target_and_reviews_it():
    source = "Kinh nghiệm phát triển API với Go, SQL và Redis."
    target = "Giải thích cách lấy đúng tập dữ liệu cho API bằng SQL."
    app = dict(requirement_id="sql:inferred", source_excerpt="phát triển API với Go, SQL và Redis",
               mode="TECHNICAL_EXPLANATION", description="Sử dụng SQL trong một API.", at_target=target,
               below_target="Lấy sai dữ liệu theo điều kiện của API.", above_target="Xử lý đúng một điều kiện lọc bổ sung.")
    review = {"entry": 1, "coverage_ok": True, "correction": "", "outcomes": [],
              "criteria": [criterion_verdict(source, conditions=[supported_condition()])]}
    lm = dspy.utils.DummyLM([{"applications": [app]}, threshold_response(target), {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    result = BlueprintBuilder(provider).build([skill("sql", jd_skill_name="SQL", jd_evidence_spans=[source])])
    obj, = result.objectives
    assert len(obj.criteria) == 1 and obj.criteria[0].at_target == target
    assert len(lm.history) == 3


@pytest.mark.parametrize("source_kind", ["verified_work", "unverified_work", "skill_mention"])
def test_blueprint_endpoint_uses_cv_work_for_an_inferred_skill(source_kind):
    claim = "Có kiến thức Java."
    work = "Dùng Java xây dựng API quản lý đơn hàng."
    span = "Java" if source_kind == "skill_mention" else work
    verified = {} if source_kind == "unverified_work" else {span: span.replace("xây dựng", "xây\ndựng")}
    personalized = source_kind == "verified_work"
    description = "Giải thích kiểu dữ liệu đầu vào của API Java." if personalized else "Giải thích kiểu dữ liệu Java."
    target = "Nêu được vai trò của kiểu dữ liệu trong Java."
    draft = {"objectives": [{"requirement_id": "java:inferred", "skill_id": "java",
                             "criteria": [{"description": description, "expected_evidence": target,
                                           "below_target": "Bỏ qua ràng buộc.", "at_target": target,
                                           "above_target": "Giải thích thêm một trường hợp biên."}],
                             "suitable_modes": [{"mode": "TECHNICAL_EXPLANATION"}]}]}
    review = {"entry": 1, "coverage_ok": True, "correction": "", "outcomes": [],
              "criteria": [criterion_verdict(work if personalized else claim, required_depth=1,
                                             conditions=[supported_condition()])]}
    lm = dspy.utils.DummyLM([{"blueprint": draft}, threshold_response(target), {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(DSPyAssessmentProvider(lm=lm))

    interview_skill = skill("java", jd_skill_name="Java", jd_evidence_spans=["Có kiến thức Java."],
                            cv_evidence_spans=[span])
    with TestClient(app) as client:
        result = client.post("/api/v2/interview/blueprint", json={
            "skills": [interview_skill.model_dump(mode="json")], "verification_sources": {"cv": verified},
        })

    assert result.status_code == 200, result.text
    objective, = result.json()["objectives"]
    assert objective["claim"] == claim
    assert objective["criteria"][0]["description"] == description
    assert objective["jd_evidence_spans"] == ["Có kiến thức Java."]
    assert objective["target_depth"] == 1 and objective["depth_evidence_spans"] == [claim]
    assert "cv_evidence_spans" not in objective
    prompts = [str(call["messages"][-1]["content"]) for call in (lm.history[0], lm.history[-1])]
    assert all(("cv_evidence_spans" in prompt) == bool(verified) for prompt in prompts)


def test_dspy_blueprint_draft_omits_fields_owned_by_the_builder():
    description = "Optimize SQL queries"
    skills = [skill(job_tasks=[{
        "task_id": "optimize", "description": description, "required_level": 3,
        "requirement_kind": "OPTIONAL", "level_basis": "EXPLICIT", "evidence_spans": [description],
    }])]
    standard = {
        "requirement_id": "postgresql:optimize", "depth": 3,
        "depth_rationale": "Nhiệm vụ yêu cầu cải thiện truy vấn dựa trên dữ kiện.",
        "outcomes": [{
            "action": "Đề xuất cải tiến cho truy vấn đã cho.",
            "evidence": "Cải tiến có căn cứ làm truy vấn hiệu quả hơn và giữ nguyên kết quả đúng.",
            "source": description, "modes": ["DEBUGGING"],
        }],
    }
    anchors = {
        "requirement_id": standard["requirement_id"],
        "anchors": [{"below_target": "Thay đổi tập kết quả đúng.",
                     "above_target": "So sánh tác động của hai cải tiến phù hợp."}],
    }
    target = standard["outcomes"][0]["evidence"]
    reference = {"requirement_id": standard["requirement_id"], "outcomes": [
        {"outcome": description, "source": description},
    ]}
    review = {
        "entry": 1, "coverage_ok": True, "correction": "",
        "criteria": [criterion_verdict(description, required_depth=3, allowed_modes=["DEBUGGING"],
                                      conditions=[supported_condition()])],
        "outcomes": [{"outcome": 1, "criterion": 1, "conditions": [1]}],
    }
    lm = dspy.utils.DummyLM([{"entries": [reference]}, {"minima": [standard]}, {"rubrics": [anchors]},
                             threshold_response(target), {"entries": [review]}])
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
    assert objective.target_depth == 3
    assert objective.criteria[0].description == standard["outcomes"][0]["action"]
    assert objective.criteria[0].at_target == standard["outcomes"][0]["evidence"]
    assert objective.criteria[0].expected_evidence == objective.criteria[0].at_target


def test_blueprint_endpoint_keeps_six_extracted_jd_outcomes():
    topics = ["HTTP", "DNS", "TLS", "TCP", "UDP", "IP"]
    task = "Giải thích kiến thức nền về HTTP, DNS, TLS, TCP, UDP và IP."
    requirement_id = "networking:fundamentals"
    reference = {"requirement_id": requirement_id, "outcomes": [{"outcome": topic, "source": topic} for topic in topics]}
    outcomes = [{"action": f"Giải thích vai trò của {topic}.", "evidence": f"Nêu đúng mục đích của {topic}.",
                 "source": topic, "modes": ["TECHNICAL_EXPLANATION"]} for topic in topics]
    minimum = {"requirement_id": requirement_id, "depth": 1, "depth_rationale": "Giải thích kiến thức nền.",
               "outcomes": outcomes}
    rubric = {"requirement_id": requirement_id, "anchors": [
        {"below_target": f"Nhầm vai trò của {topic}.", "above_target": f"Giải thích thêm giới hạn của {topic}."}
        for topic in topics
    ]}
    review = {"entry": 1, "coverage_ok": True, "correction": "", "criteria": [
        criterion_verdict(topic, criterion=index, required_depth=1, conditions=[supported_condition()])
        for index, topic in enumerate(topics, 1)
    ], "outcomes": [{"outcome": index, "criterion": index, "conditions": [1]}
                    for index in range(1, len(topics) + 1)]}
    lm = dspy.utils.DummyLM([{"entries": [reference]}, {"minima": [minimum]}, {"rubrics": [rubric]},
                            threshold_response(*(outcome["evidence"] for outcome in outcomes)), {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(DSPyAssessmentProvider(lm=lm))
    interview_skill = skill("networking", job_tasks=[{
        "task_id": "fundamentals", "required_level": 2, "level_basis": "EXPLICIT", "evidence_spans": [task],
    }])

    with TestClient(app) as client:
        response = client.post("/api/v2/interview/blueprint", json={"skills": [interview_skill.model_dump(mode="json")]})

    assert response.status_code == 200, response.text
    objective, = response.json()["objectives"]
    assert [criterion["description"] for criterion in objective["criteria"]] == [outcome["action"] for outcome in outcomes]
    assert explicit_task_outcomes(task) == topics


@pytest.mark.parametrize(("task", "depth", "modes", "repair_depth", "repair_modes", "feedback"), [
    ("Chẩn đoán nguyên nhân truy vấn trả về bản ghi trùng.", 2, ["DEBUGGING"], 3, ["DEBUGGING"], "L3"),
    ("Phối hợp với đồng đội để thống nhất yêu cầu.", 2, ["BEHAVIORAL", "DESIGN"], 2, ["BEHAVIORAL"], "BEHAVIORAL"),
    ("Viết truy vấn SQL cho báo cáo.", 2, ["TECHNICAL_EXPLANATION"], 2, ["CODING"], "CODING"),
])
def test_clear_jd_intent_replans_the_minimum_before_drafting(task, depth, modes, repair_depth, repair_modes, feedback):
    class RetryingMinimum(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.prepared = []
            self.drafted = []

        def prepare_task_minima(self, context):
            self.prepared.append(json.loads(context)["minimum_corrections"])
            first = len(self.prepared) == 1
            return [TaskMinimum(
                requirement_id="sql:main", depth=depth if first else repair_depth,
                depth_rationale="Áp dụng độ sâu cho hành động đã nêu.",
                outcomes=[{
                    "action": task, "evidence": "Cho thấy kết quả của nhiệm vụ dựa trên dữ kiện đã cho.",
                    "source": task, "modes": modes if first else repair_modes,
                }],
            )]

        def blueprint(self, context):
            self.drafted.append(json.loads(context))
            return super().blueprint(context)

    provider = RetryingMinimum()
    skills = [skill("sql", job_tasks=[{
        "task_id": "main", "description": task, "evidence_spans": [task], "required_level": 2,
    }])]
    objective, = BlueprintBuilder(provider).build(skills).objectives
    assert provider.prepared[0] == {}
    assert feedback in provider.prepared[1]["sql:main"]
    assert len(provider.drafted) == 1
    assert objective.target_depth == repair_depth
    assert [mode.mode.value for mode in objective.suitable_modes] == repair_modes


@pytest.mark.parametrize("broken", ["missing", "duplicate", "scope", "source", "depth", "modes", "target", "anchors"])
def test_review_requires_affirmative_grounded_verdicts_for_each_criterion(broken):
    source = "Viết script xuất báo cáo và kiểm tra tệp đầu ra."
    checks = [
        criterion_verdict("Viết script", allowed_modes=["CODING"]),
        criterion_verdict("kiểm tra tệp đầu ra", criterion=2),
    ]
    anchors = [
        {"modes": [mode], "at_target": "Tệp đúng.", "below_target": "Tệp sai.", "essential": True, "conditions": []}
        for mode in ("CODING", "TECHNICAL_EXPLANATION")
    ]
    entry = {"requirement": {"description": source, "jd_evidence_spans": [source], "inferred": False},
             "target_depth": 2, "criteria": anchors, "jd_outcomes": []}
    coverage = broken != "scope"
    if broken == "missing":
        checks.pop()
    elif broken == "duplicate":
        checks[1]["criterion"] = 1
    elif broken == "source":
        checks[1]["source"] = "Bắt buộc Python"
    elif broken == "depth":
        checks[1]["required_depth"] = 3
    elif broken == "modes":
        anchors[1]["modes"].append("DESIGN")
    elif broken != "scope":
        checks[1][f"{broken}_ok"] = False
        checks[1]["correction"] = "Giữ đúng phạm vi của việc kiểm tra tệp."
    verdict = RequirementReview(entry=1, coverage_ok=coverage, correction="", criteria=checks, outcomes=[])
    if broken in {"missing", "duplicate"}:
        with pytest.raises(ValueError, match="every criterion exactly once"):
            review_feedback([verdict], [entry], ("script:main",))
        return
    result = review_feedback([verdict], [entry], ("script:main",))
    if broken == "anchors":
        assert "Criterion 2" in result.rubric_corrections["script:main"]
        assert not result.minimum_corrections
    else:
        assert result.minimum_corrections.keys() == {"script:main"}
        assert not result.rubric_corrections


@pytest.mark.parametrize(("source", "excerpt", "grounded"), [
    ("Quen thuộc AWS (S3, EC2).", "S3", True),
    ("Có kinh nghiệm dùng R.", "R", True),
    ("Có kinh nghiệm dùng RDS.", "R", False),
    ("Có kinh nghiệm dùng C++.", "C", False),
    ("Có kinh nghiệm dùng C#.", "C#", True),
    ("Có kinh nghiệm dùng S3.", " ", False),
])
def test_review_grounds_short_jd_excerpts_only_when_complete(source, excerpt, grounded):
    entry = {
        "requirement": {"description": source, "jd_evidence_spans": [], "inferred": False},
        "target_depth": 2, "jd_outcomes": [], "criteria": [{
            "modes": ["TECHNICAL_EXPLANATION"], "at_target": "Giải thích cách dùng kỹ năng trong JD.",
            "below_target": "Chưa giải thích được cách dùng.", "essential": True, "conditions": [],
        }],
    }
    verdict = RequirementReview(entry=1, coverage_ok=True, correction="", outcomes=[],
                                criteria=[criterion_verdict(excerpt)])

    result = review_feedback([verdict], [entry], ("short-skill:main",))

    assert (not result.minimum_corrections) == grounded
    assert not result.rubric_corrections


@pytest.mark.parametrize("extra_field", ["at_target", "expected_evidence"])
def test_omitted_resolution_and_added_threshold_condition_are_both_rejected(extra_field):
    task = "Chẩn đoán và xử lý sự cố trên nền tảng dữ liệu."
    diagnosis = "Nêu nguyên nhân có căn cứ từ các log được cho."
    extra = "Nộp biên bản theo mẫu nội bộ."
    criterion = {"criterion": 1, "modes": ["DEBUGGING"], "essential": True, "below_target": "Nêu triệu chứng.",
                 "at_target": diagnosis, "expected_evidence": diagnosis}
    criterion[extra_field] += f" {extra}"
    entry = {"requirement": {"description": task, "jd_evidence_spans": [task], "inferred": False},
             "target_depth": 3, "criteria": [criterion], "jd_outcomes": [
                 {"outcome": "Chẩn đoán nguyên nhân.", "source": "Chẩn đoán"},
                 {"outcome": "Thực hiện biện pháp xử lý tương ứng.", "source": "xử lý sự cố"},
             ]}
    assert "jd_outcomes" not in threshold_input([entry])
    target, evidence = ([diagnosis, extra], [diagnosis]) if extra_field == "at_target" else ([diagnosis], [diagnosis, extra])
    thresholds = RequirementConditions(entry=1, criteria=[
        {"criterion": 1, "target_segments": target, "evidence_segments": evidence},
    ])
    attach_thresholds([entry], [thresholds])
    unsupported = 2 if extra_field == "at_target" else 3
    conditions = [supported_condition(index) for index in range(1, 4)]
    conditions[unsupported - 1]["justified"] = False
    verdict = RequirementReview(
        entry=1, coverage_ok=True, correction="",
        criteria=[criterion_verdict(task, required_depth=3, allowed_modes=["DEBUGGING"], conditions=conditions)],
        outcomes=[{"outcome": 1, "criterion": 1, "conditions": [1]},
                  {"outcome": 2, "criterion": 0, "conditions": []}],
    )
    correction = review_feedback([verdict], [entry], ("incident:main",)).minimum_corrections["incident:main"]
    assert "Thực hiện biện pháp xử lý tương ứng." in correction
    assert extra in correction
    assert len(explicit_task_outcomes(task)) == 2


def test_threshold_extraction_cannot_drop_required_words():
    entries = [{"criteria": [{"criterion": 1, "at_target": "Complete the task and attach a video.",
                              "expected_evidence": "Complete the task and attach a video."}]}]
    thresholds = [RequirementConditions.model_validate(threshold_response("Complete the task.")["entries"][0])]
    with pytest.raises(ValueError, match="preserve every word"):
        attach_thresholds(entries, thresholds)


def test_mapping_cannot_use_evidence_outside_at_target():
    task = "Xử lý sự cố."
    criterion = {"criterion": 1, "modes": ["DEBUGGING"], "essential": True, "below_target": "Nêu triệu chứng.",
                 "at_target": "Nêu được nguyên nhân.", "expected_evidence": "Áp dụng biện pháp xử lý."}
    entry = {
        "requirement": {"description": task, "jd_evidence_spans": [task], "inferred": False},
        "target_depth": 3, "criteria": [criterion], "jd_outcomes": [{"outcome": task, "source": task}],
    }
    attach_thresholds([entry], [RequirementConditions(entry=1, criteria=[{
        "criterion": 1, "target_segments": [criterion["at_target"]], "evidence_segments": [criterion["expected_evidence"]],
    }])])
    verdict = RequirementReview(
        entry=1, coverage_ok=True, correction="",
        criteria=[criterion_verdict(task, required_depth=3, allowed_modes=["DEBUGGING"],
                                    conditions=[supported_condition(1), supported_condition(2)])],
        outcomes=[{"outcome": 1, "criterion": 1, "conditions": [2]}],
    )
    result = review_feedback([verdict], [entry], ("incident:main",))
    assert task in result.minimum_corrections["incident:main"]


@pytest.mark.parametrize("misclassified", [False, True])
def test_minimum_review_replans_only_the_rejected_task_and_keeps_rubric_only_minima(misclassified):
    class ReviewingProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.prepared = []
            self.reviewed = []

        def prepare_task_minima(self, context):
            payload = json.loads(context)
            self.prepared.append(payload)
            return [TaskMinimum(
                requirement_id=key, depth=2, depth_rationale="Áp dụng quy tắc trên mẫu.",
                outcomes=[{
                    "action": req["description"], "source": req["description"],
                    "evidence": f"Áp dụng trên dữ liệu mẫu và chỉ ra đầu ra {len(self.prepared)}.",
                    "modes": [Mode.TECHNICAL_EXPLANATION],
                }],
            ) for key, req in payload["requirements"].items()]

        def review_blueprint(self, context, keys):
            entries = json.loads(context)["entries"]
            self.reviewed.append({entry["objective"]["requirement_id"]: entry for entry in entries})
            if len(self.reviewed) == 1:
                corrections = BlueprintReview(
                    rubric_corrections={keys[1]: "Mô tả thiếu sót ở mốc dưới chuẩn."}
                )
                rejected = corrections.rubric_corrections if misclassified else corrections.minimum_corrections
                rejected[keys[0]] = "Kiểm tra đầu ra cụ thể."
                return corrections
            if misclassified and len(self.reviewed) == 2:
                return BlueprintReview(rubric_corrections={keys[0]: "Kiểm tra đầu ra cụ thể."})
            return BlueprintReview()

    skills = [
        skill(name, job_tasks=[{
            "task_id": "apply", "description": task, "required_level": 2, "evidence_spans": [task],
        }])
        for name, task in [("parse", "Chuẩn hóa tên khách hàng."), ("load", "Nạp dữ liệu vào kho.")]
    ]
    provider = ReviewingProvider()
    result = BlueprintBuilder(provider).build(skills)

    assert [list(payload["requirements"]) for payload in provider.prepared] == [
        ["parse:apply", "load:apply"], ["parse:apply"],
    ]
    assert provider.prepared[1]["minimum_corrections"] == {"parse:apply": "Kiểm tra đầu ra cụ thể."}
    assert provider.reviewed[0]["load:apply"]["task_minimum"] == provider.reviewed[1]["load:apply"]["task_minimum"]
    if misclassified:
        assert list(provider.reviewed[2]) == ["parse:apply"]
    assert result.objectives[0].criteria[0].at_target.endswith("đầu ra 2.")
    assert result.objectives[1].criteria[0].at_target.endswith("đầu ra 1.")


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


@pytest.mark.parametrize(("task", "expected_mode", "expected_depth"), [
    ("Kiểm tra lại bản sửa lỗi hoạt động như kỳ vọng.", Mode.TECHNICAL_EXPLANATION, 2),
    ("Chẩn đoán sự cố backend với hướng dẫn của kỹ sư.", Mode.DEBUGGING, 3),
    ("Có tiếp xúc với Redis hoặc Kafka.", Mode.TECHNICAL_EXPLANATION, 1),
])
def test_task_intent_distinguishes_technical_work_from_prior_experience(task, expected_mode, expected_depth):
    modes = task_intent_modes(task)
    assert modes == [expected_mode]
    assert explicit_task_depth(task, modes)[0] == expected_depth


def test_explicit_task_with_inferred_proficiency_stays_specific_and_preserves_coding():
    description = "Viết và tối ưu truy vấn SQL cho báo cáo tuần."
    cv_work = "Dùng SQL để kiểm tra mã đơn hàng trùng."
    skills = [skill("sql", cv_evidence_spans=[cv_work], job_tasks=[{
        "task_id": "reports", "description": description, "evidence_spans": [description],
        "required_level": 2, "level_basis": "INFERRED",
    }])]
    requirements = requirements_for(skills, VerificationSources(cv={cv_work: cv_work}))
    payload = json.loads(BlueprintBuilder(ScriptedProvider())._batch_context(requirements))
    assert payload["requirements"]["sql:reports"]["inferred"] is False
    assert payload["requirements"]["sql:reports"]["proficiency_inferred"] is True
    assert "cv_evidence_spans" not in payload["requirements"]["sql:reports"]
    assert payload["coding_eligible_requirements"] == ["sql:reports"]
    assert payload["explicit_target_depths"] == {"sql:reports": 3}


def test_diagnosis_criteria_may_propose_an_investigation_without_proposing_a_fix():
    assert not asks_for_remediation("Đề xuất cách kiểm chứng giả thuyết về nguyên nhân.")
    assert asks_for_remediation("Đề xuất cách sửa lỗi sau khi tìm ra nguyên nhân.")
    assert asks_for_remediation("Propose a fix for the observed failure.")


def test_explicit_outcomes_keep_conjunctive_topics_and_respect_alternatives():
    assert explicit_task_outcomes("Giải thích kiến thức nền về HTTP, DNS và TLS.") == ["HTTP", "DNS", "TLS"]
    assert explicit_task_outcomes("Giải thích kiến thức nền về MySQL hoặc SQL Server.") == []
    assert explicit_task_outcomes("Rà soát yêu cầu để xác định tình huống kiểm thử và ghi nhận lỗi.") == []


def test_open_sql_rubric_checks_correct_results_and_performance_without_prescribing_a_method():
    class UnusedProvider(ScriptedProvider):
        def blueprint(self, _):
            pytest.fail("An open SQL writing and optimization task has two well-defined outcomes")

    description = "Viết và tối ưu truy vấn SQL cho báo cáo tuần."
    skills = [skill("sql", job_tasks=[{
        "description": description, "evidence_spans": [description], "required_level": 3,
    }])]
    objective, = BlueprintBuilder(UnusedProvider()).build(skills).objectives
    assert objective.target_depth == 3 and objective.extension_depth == 4
    assert [mode.mode for mode in objective.suitable_modes] == [Mode.CODING, Mode.DEBUGGING]
    correct, improve = objective.criteria
    assert "tập kết quả" in correct.at_target and "hiệu quả hơn" in improve.at_target
    assert all("chỉ mục" not in criterion.above_target for criterion in objective.criteria)


@pytest.mark.parametrize("allow_extension", [True, False])
def test_manual_test_rubric_uses_a_controlled_variant_for_higher_evidence(allow_extension, monkeypatch):
    description = "Thực hiện các ca kiểm thử thủ công trên ứng dụng web và API."
    skills = [skill("qa", job_tasks=[{
        "description": description, "evidence_spans": ["Run manual test cases for both web and API."], "required_level": 2,
    }])]
    provider = ScriptedProvider()
    monkeypatch.setattr(provider, "blueprint", lambda _: pytest.fail("The manual-test rubric should be fixed"))
    policy = InterviewPolicy(allow_extension_probes=allow_extension)
    builder = BlueprintBuilder(provider, policy)
    objective, = builder.build(skills).objectives

    assert objective.target_depth == 2 and objective.extension_depth == (3 if allow_extension else None)
    assert [item.mode for item in objective.suitable_modes] == [Mode.TECHNICAL_EXPLANATION]
    assert [item.description for item in objective.criteria] == [
        "Thực thi ca kiểm thử thủ công cho web.", "Thực thi ca kiểm thử thủ công cho API.",
    ]
    for criterion in objective.criteria:
        assert criterion.expected_evidence == criterion.at_target
        assert "biến thể chỉ đổi một điều kiện" in criterion.above_target
        assert "biến thể" not in criterion.at_target


def test_pipeline_rubric_requires_applying_a_step_to_input_and_getting_the_right_output(monkeypatch):
    description = "Support the development of an ETL or ELT pipeline to collect, transform and organize data."
    skills = [skill("pipeline", job_tasks=[{
        "description": description, "evidence_spans": [description], "required_level": 2,
    }])]
    provider = ScriptedProvider()
    monkeypatch.setattr(provider, "blueprint", lambda _: pytest.fail("The pipeline rubric should be fixed"))
    objective, = BlueprintBuilder(provider).build(skills).objectives
    criterion, = objective.criteria

    assert objective.target_depth == 2 and objective.extension_depth == 3
    assert [item.mode for item in objective.suitable_modes] == [Mode.TECHNICAL_EXPLANATION]
    assert criterion.expected_evidence == criterion.at_target
    assert "dữ liệu đầu vào đã cho" in criterion.at_target and "kết quả đầu ra đúng" in criterion.at_target
    assert "Chỉ gọi tên" in criterion.below_target


def test_built_in_blueprint_also_requires_review():
    task = "Run manual test cases for both web and API."
    skills = [skill("qa", job_tasks=[{
        "task_id": "main", "description": task, "evidence_spans": [task], "required_level": 2,
    }])]
    objective, = BlueprintBuilder(ScriptedProvider()).build(skills).objectives
    targets = [item.at_target for item in objective.criteria]
    reference = {"requirement_id": "qa:main", "outcomes": [
        {"outcome": label, "source": task} for label in explicit_task_outcomes(task)
    ]}
    review = {
        "entry": 1, "coverage_ok": True, "correction": "",
        "criteria": [criterion_verdict(task, criterion=index, conditions=[supported_condition()]) for index in (1, 2)],
        "outcomes": [{"outcome": index, "criterion": index, "conditions": [1]} for index in (1, 2)],
    }
    lm = dspy.utils.DummyLM([{"entries": [reference]}, threshold_response(*targets), {"entries": [review]}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    objective, = BlueprintBuilder(provider).build(skills).objectives
    assert len(objective.criteria) == 2
    assert len(lm.history) == 3


def test_manual_test_with_additional_jd_duty_still_uses_the_drafter():
    description = "Run manual tests for web and API."
    source = "Run manual tests for web and API, then report results to the release lead."
    skills = [skill("qa", job_tasks=[{"description": description, "evidence_spans": [source], "required_level": 2}])]

    class RecordingProvider(ScriptedProvider):
        calls = 0

        def blueprint(self, context):
            self.calls += 1
            return super().blueprint(context)

    provider = RecordingProvider()
    provider.criterion_count = 2
    BlueprintBuilder(provider).build(skills)
    assert provider.calls == 1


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
    assert "second:inferred" in provider.generated[1]["criteria_to_revise"]


def test_metric_reading_uses_the_named_tool_clause_and_still_requires_review():
    class Reviewer(ScriptedProvider):
        def review_blueprint(self, context, keys):
            entry, = json.loads(context)["entries"]
            assert entry["objective"]["criteria"][0]["description"] == "Đọc metric Prometheus/Grafana"
            return {}

        def blueprint(self, context):
            pytest.fail("A scoped metric-reading task already has a source-grounded draft")

    jd = "- Đọc metric Prometheus/Grafana, đề xuất SLI/SLO cho độ trễ và tham gia on-call."
    result = BlueprintBuilder(Reviewer()).build([skill("grafana", jd_skill_name="Grafana", jd_evidence_spans=[jd])])
    obj, = result.objectives
    assert obj.target_depth == 2
    assert obj.depth_evidence_spans == ["Đọc metric Prometheus/Grafana"]
    qualified = skill("grafana", jd_skill_name="Grafana",
                      jd_evidence_spans=["Đọc metric Grafana, đặc biệt là p95 ở giờ cao điểm."])
    requirement, = requirements_for([qualified]).values()
    assert not requirement.get("metric_reading")


@pytest.mark.parametrize("corrected", [True, False])
def test_blueprint_endpoint_recovers_from_ungrounded_depth_quote(corrected):
    source = "Working knowledge of relational databases (PostgreSQL or MySQL)"
    skills = [skill("unit-tests"), skill("relational-databases", job_tasks=[{
        "task_id": "database", "required_level": 2.5,
        "level_basis": "EXPLICIT", "evidence_spans": [source],
    }])]
    key = "relational-databases:database"

    class DepthProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.generated = []
            self.reviewed = []

        def blueprint(self, context):
            payload = json.loads(context)
            self.generated.append(payload)
            draft = super().blueprint(context)
            for item in draft.objectives:
                if item.requirement_id == key:
                    item.target_depth = 3
                    item.extension_depth = 4
                    item.depth_basis = "TASK_INTERPRETATION"
                    item.depth_rationale = "Assess practical relational database skills."
                    item.depth_evidence_spans = [
                        "relational databases (PostgreSQL or MySQL)" if corrected and "rubric_corrections" in payload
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
    assert sorted(provider.reviewed) == sorted([("unit-tests:inferred",), (key,)])
    retry = next(payload for payload in provider.generated if key in payload.get("rubric_corrections", {}))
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

    with pytest.raises(BlueprintUnavailableError) as failure:
        BlueprintBuilder(WrongCoverageProvider()).build([skill(f"skill-{index}") for index in range(8)])
    assert "every requirement exactly once" in str(failure.value.__cause__)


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
    with pytest.raises(BlueprintUnavailableError) as failure:
        BlueprintBuilder(ExtensionProvider(), InterviewPolicy(allow_extension_probes=True)).build([skill()])
    assert "Extension depth" in str(failure.value.__cause__)
