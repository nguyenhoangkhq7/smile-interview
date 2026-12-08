"""JD-grounded mode selection through both blueprint entry points."""
import json
from pathlib import Path

import pytest

from adaptive_questioning.evidence.coding_intent import requests_code
from adaptive_questioning.evidence.models import BlueprintRequest, Mode, StartRequest, SuitableMode
from adaptive_questioning.evidence.planning import plan_recheck
from test_evidence_workflow import setup, skill, skill_with_task


@pytest.mark.parametrize(("description", "expected"), [
    ("Configure EC2 security groups", False),
    ("Implement EC2 access controls", False),
    ("Tạo bucket và tải tệp lên S3 bằng AWS CLI", False),
    ("Write an operational runbook for Kubernetes", False),
    ("Implement CI/CD pipelines for backend services", False),
    ("Cài đặt thư viện cho ứng dụng trên EC2", False),
    ("Explain how to write Python scripts", False),
    ("Writing code is not required", False),
    ("Không yêu cầu viết mã nguồn", False),
    ("Write a code review for a Python script", False),
    ("Write a boto3 script to check EC2 instance tags", True),
    ("Implement a REST API for S3 uploads", True),
    ("Viết tập lệnh Python để kiểm tra quyền truy cập S3", True),
    ("Develop reusable Terraform modules", True),
    ("Experience developing native iOS applications using Swift", True),
    ("Write SQL queries for monthly totals", True),
    ("Có thể triển khai bài coding Python ngắn trong vòng kỹ thuật.", True),
    ("Có thể có bài SQL trên dữ liệu đơn hàng.", True),
    ("Không yêu cầu bài coding Python trong vòng kỹ thuật.", False),
])
def test_authoring_requires_a_code_deliverable(description, expected):
    assert requests_code(description) is expected


def force_coding_proposal(provider, monkeypatch):
    build = provider.blueprint

    def propose(context):
        draft = build(context)
        for objective in draft.objectives:
            objective.suitable_modes = [SuitableMode(mode=Mode.CODING)]
        return draft

    monkeypatch.setattr(provider, "blueprint", propose)


@pytest.mark.parametrize(("skill_id", "task", "expected"), [
    ("ec2", "Implement EC2 access controls", Mode.TECHNICAL_EXPLANATION),
    ("aws", "Diagnose S3 access errors", Mode.DEBUGGING),
    ("aws", "Design an AWS network for high availability", Mode.DESIGN),
    ("git", "Stage and commit files in Git", Mode.TECHNICAL_EXPLANATION),
    ("algorithms", None, Mode.TECHNICAL_EXPLANATION),
    ("ec2", "Write a Python function to check EC2 tags", Mode.CODING),
    ("s3", "Viết script để tải tệp lên S3", Mode.CODING),
])
def test_mixed_and_focused_enforce_jd_even_when_provider_only_proposes_coding(
    setup, monkeypatch, skill_id, task, expected,
):
    provider, engine, _ = setup
    force_coding_proposal(provider, monkeypatch)
    skills = [skill_with_task(skill_id, task) if task else skill(skill_id)]
    blueprint = engine.build_blueprint(BlueprintRequest(skills=skills))
    assert [item.mode for item in blueprint.objectives[0].suitable_modes] == [expected]
    result = engine.start(StartRequest(session_id="mixed", skills=skills))
    assert result.public.pending_turn.mode == expected
    focused = StartRequest(session_id="focused", skills=skills, blueprint=blueprint,
                           config={"focused_question_mode": "CODING"})
    if expected == Mode.CODING:
        assert engine.start(focused).public.pending_turn.mode == Mode.CODING
    else:
        with pytest.raises(ValueError, match="Không có mục tiêu phù hợp dạng"):
            engine.start(focused)


def test_source_quotes_block_an_invented_sdk_task_and_cv_cannot_override_them(setup, monkeypatch):
    provider, engine, _ = setup
    force_coding_proposal(provider, monkeypatch)
    aws = skill_with_task("aws", "Write a Python script for S3", cv_evidence_spans=["Write boto3 scripts"])
    aws.job_tasks[0].evidence_spans = ["Familiarity with S3"]
    python = skill_with_task("python", "Write Python scripts")
    result = engine.start(StartRequest(session_id="two-skills", skills=[aws, python],
                                       config={"focused_question_mode": "CODING"}))
    assert result.snapshot.pending_turn.skill_id == "python"
    aws_state = next(state for state in result.snapshot.objectives.values() if state.objective.skill_id == "aws")
    assert aws_state.excluded_reason == "MODE_FILTER"


def test_shared_jd_sentence_does_not_assign_sql_programming_to_ec2(setup, monkeypatch):
    provider, engine, _ = setup
    force_coding_proposal(provider, monkeypatch)
    source = "Configure EC2 security groups and write SQL queries for reporting"
    skills = [skill_with_task("ec2", source), skill_with_task("sql", source)]
    blueprint = engine.build_blueprint(BlueprintRequest(skills=skills))
    by_skill = {o.skill_id: o.suitable_modes[0].mode for o in blueprint.objectives}
    assert by_skill == {"ec2": Mode.TECHNICAL_EXPLANATION, "sql": Mode.CODING}


def test_old_skill_with_only_a_jd_quote_needs_a_named_coding_duty(setup, monkeypatch):
    provider, engine, _ = setup
    force_coding_proposal(provider, monkeypatch)
    source = "Deploy services on EC2 and write Python scripts"
    skills = [skill(name, jd_evidence_spans=[source]) for name in ["ec2", "python"]]
    blueprint = engine.build_blueprint(BlueprintRequest(skills=skills))
    assert [o.suitable_modes[0].mode for o in blueprint.objectives] == [Mode.TECHNICAL_EXPLANATION, Mode.CODING]


@pytest.mark.parametrize("declared_coverage", [[], [0]])
def test_coding_only_covers_the_script_in_a_combined_cloud_objective(setup, monkeypatch, declared_coverage):
    provider, engine, _ = setup
    skills = [skill_with_task("aws", "Configure EC2 security groups and write a Python script to inventory S3")]
    provider.criterion_count = 2
    generate = provider.blueprint

    def mixed_draft(context):
        draft = generate(context)
        objective = draft.objectives[0]
        objective.criteria[0].at_target = "Cấu hình quyền truy cập EC2"
        objective.criteria[1].at_target = "Viết script Python để thống kê các bucket S3"
        objective.suitable_modes = [SuitableMode(mode=Mode.CODING, criterion_indices=declared_coverage)]
        return draft

    monkeypatch.setattr(provider, "blueprint", mixed_draft)
    blueprint = engine.build_blueprint(BlueprintRequest(skills=skills))
    obj = blueprint.objectives[0]
    assert {m.mode: m.criterion_indices for m in obj.suitable_modes} == {
        Mode.CODING: [1], Mode.TECHNICAL_EXPLANATION: [0],
    }
    for criterion, expected in zip(obj.criteria, [Mode.TECHNICAL_EXPLANATION, Mode.CODING]):
        states, _ = plan_recheck(blueprint, obj.objective_id, criterion.criterion_id)
        assert states[obj.objective_id].selected_mode == expected


def test_saved_s3_blueprint_repaired_on_start_and_recheck_without_model_redraft(setup, monkeypatch):
    provider, engine, _ = setup
    dataset = Path(__file__).resolve().parents[1] / "adaptive_questioning/optimization/results/module3_100_cases.json"
    case = next(c for c in json.loads(dataset.read_text(encoding="utf-8"))["cases"] if c["case_id"] == "m3_case_058")
    request = StartRequest(session_id="legacy-s3", skills=[case["interview_skill"]], blueprint=case["blueprint"])
    before = request.blueprint.objectives[0]
    assert before.suitable_modes[0].mode == Mode.CODING
    monkeypatch.setattr(provider, "blueprint", lambda *_: pytest.fail("Saved blueprint should be repaired locally"))
    for _ in range(2):
        result = engine.start(request)
        assert result.public.pending_turn.mode == Mode.TECHNICAL_EXPLANATION
        repaired = result.snapshot.objectives[before.objective_id].objective
        assert "bucket" in repaired.criteria[0].at_target and "upload file" in repaired.criteria[0].at_target
        assert "CLI" not in repaired.criteria[0].expected_evidence
        assert repaired.criteria[0].criterion_id == before.criteria[0].criterion_id
        request.blueprint.objectives = [repaired]
        states, _ = plan_recheck(request.blueprint, repaired.objective_id, repaired.criteria[0].criterion_id)
        assert states[repaired.objective_id].selected_mode == Mode.TECHNICAL_EXPLANATION


def test_legacy_endpoint_task_keeps_its_behavior_after_mode_conversion(setup):
    _, engine, _ = setup
    dataset = Path(__file__).resolve().parents[1] / "adaptive_questioning/optimization/results/module3_100_cases.json"
    case = next(c for c in json.loads(dataset.read_text(encoding="utf-8"))["cases"] if c["case_id"] == "m3_case_022")
    result = engine.start(StartRequest(session_id="endpoint", skills=[case["interview_skill"]], blueprint=case["blueprint"]))
    turn = result.snapshot.pending_turn
    criterion = result.snapshot.objectives[turn.objective_id].objective.criteria[0]
    assert "lưu trữ backend" in criterion.at_target and "HTTP request" in criterion.expected_evidence
    assert turn.mode == Mode.TECHNICAL_EXPLANATION


def test_legacy_cloud_exposure_blueprint_reuses_criterion_in_explanation_mode(setup, monkeypatch):
    provider, engine, _ = setup
    dataset = Path(__file__).resolve().parents[1] / "adaptive_questioning/optimization/results/module3_100_cases.json"
    case = next(c for c in json.loads(dataset.read_text(encoding="utf-8"))["cases"] if c["case_id"] == "m3_case_023")
    request = StartRequest(session_id="legacy-cloud", skills=[case["interview_skill"]], blueprint=case["blueprint"])
    original = request.blueprint.objectives[0]
    assert original.suitable_modes[0].mode == Mode.DESIGN
    monkeypatch.setattr(provider, "blueprint", lambda *_: pytest.fail("A mode repair must reuse the saved rubric"))
    snapshot = engine.start(request).snapshot
    turn = snapshot.pending_turn
    assert turn.mode == Mode.TECHNICAL_EXPLANATION
    assert snapshot.objectives[turn.objective_id].objective.criteria == original.criteria
