"""Regressions from the CV/JD account audit, using synthetic, non-personal examples."""
import pytest

from adaptive_questioning.evidence.conversation import grounded_practice_feedback
from adaptive_questioning.evidence.dspy_modules import RequestedAnswerCheck, TaskReviewReading
from adaptive_questioning.evidence.models import (
    Judgment, Mode, Observation, Question, RequirementCheck, VerificationSources,
)
from adaptive_questioning.evidence.planning import covered_skill_aliases, requirements_for
from adaptive_questioning.evidence.planning import BlueprintBuilder
from adaptive_questioning.evidence.coding_language_policy import required_language
from adaptive_questioning.evidence.question_reserve import deterministic_fallback_question
from adaptive_questioning.evidence.question_validation import validate_question
from adaptive_questioning.evidence.requirements import freeze_requirements, reconcile_requirements
from skill_gap.domain.models import TaskEvidenceReview
from test_evidence_workflow import setup, skill, skill_with_task, start


def test_framework_coding_uses_its_runtime_language():
    assert required_language('spring-boot', 'Spring Boot', 'Triển khai hàm xử lý dữ liệu.') == 'java'
    assert required_language('react', 'React', 'Xử lý dữ liệu.') == 'javascript'
    assert required_language('redis', 'Redis', 'Thiết kế cache.') is None


def test_offline_coding_blueprint_does_not_become_theory():
    row = skill_with_task('javascript', 'Viết một hàm JavaScript tính tổng.', required_proficiency=1)
    reqs = requirements_for([row])
    key, req = next(iter(reqs.items()))
    obj = BlueprintBuilder(None)._deterministic_scaffold(key, req)
    assert obj.target_depth >= 2
    assert Mode.CODING in [entry.mode for entry in obj.suitable_modes]


def test_unasked_fix_does_not_downgrade_a_correct_cause(setup):
    _, engine, _ = setup
    turn = start(engine).snapshot.pending_turn
    turn.answer = "Response cũ về muộn ghi đè state mới."
    turn.evidence_requirements = freeze_requirements(["Giải thích nguyên nhân.", "Đề xuất bản sửa."])
    result = Judgment(feedback="", observations=[Observation(
        criterion_id=turn.question.criterion_ids[0], observation="UNCLEAR", performance="UNDETERMINED",
        rationale="Chưa nêu bản sửa.", unresolved_aspects=["Đề xuất bản sửa."],
    )], requirement_checks=[
        RequirementCheck(requirement_id=1, status="PRESENT", response_excerpt=turn.answer),
        RequirementCheck(requirement_id=2, status="NOT_ASKED"),
    ])
    reconcile_requirements(result, turn, [], voice_punctuation=False)
    assert result.observations[0].performance == "AT_TARGET"
    assert not result.observations[0].unresolved_aspects


def test_all_unasked_checks_cannot_establish_success(setup):
    _, engine, _ = setup
    turn = start(engine).snapshot.pending_turn
    turn.evidence_requirements = freeze_requirements(["Viết bản sửa."])
    result = Judgment(feedback="", observations=[Observation(
        criterion_id=turn.question.criterion_ids[0], observation="SUPPORTS", performance="AT_TARGET",
        rationale="Nêu đúng cơ chế.",
    )], requirement_checks=[RequirementCheck(requirement_id=1, status="NOT_ASKED")])
    reconcile_requirements(result, turn, [], voice_punctuation=False)
    assert result.observations[0].performance == "UNDETERMINED"
    assert not result.observations[0].unresolved_aspects


def test_practice_feedback_does_not_invent_a_gap_already_covered(setup):
    _, engine, _ = setup
    turn = start(engine).snapshot.pending_turn
    turn.answer = "Tôi hủy fetch bằng AbortController trong cleanup và bỏ qua AbortError."
    turn.evidence_requirements = freeze_requirements(["Xử lý hủy request và AbortError."])
    result = Judgment(feedback="Bạn nên bổ sung xử lý AbortError.", observations=[], requirement_checks=[
        RequirementCheck(requirement_id=1, status="PRESENT", response_excerpt=turn.answer),
    ])
    feedback = grounded_practice_feedback(result, turn)
    assert "đáp ứng yêu cầu đã hỏi" in feedback
    assert "nên bổ sung" not in feedback
    assert turn.answer in feedback


def test_reviewer_checks_require_a_visible_request_quote():
    reading = TaskReviewReading(response_kind="DIAGNOSE", depth_evidence="Tìm nguyên nhân.",
        complexity={"multiple_interacting_rules": False, "coupled_states_or_conflict": False},
        difficulty_evidence="Một nguyên nhân.", coherent=True, premise_check="Đủ dữ kiện.",
        safety_verdict="ALIGNED", requested_checks=[
            RequestedAnswerCheck(prompt_excerpt="Vì sao dữ liệu cũ ghi đè?", check="Chỉ ra race condition."),
            RequestedAnswerCheck(prompt_excerpt="Hãy sửa đoạn mã.", check="Đề xuất cleanup."),
        ])
    assert reading.grounded_checks("Vì sao dữ liệu cũ ghi đè?") == ["Chỉ ra race condition."]


def test_bulleted_skill_sources_share_the_reviewed_duty():
    duty = "Viết unit test và integration test bằng Jest hoặc JUnit."
    owner = skill_with_task("unit-test", duty)
    owner.job_tasks[0].cv_review = TaskEvidenceReview(status="NEEDS_VERIFICATION")
    child = skill("junit", jd_evidence_spans=["- " + duty])
    assert covered_skill_aliases([owner, child]) == {"junit": "unit-test"}
    assert len(requirements_for([owner, child])) == 1


def test_compound_capability_does_not_create_three_identical_targets():
    source = "Nắm vững cấu trúc dữ liệu và giải thuật."
    rows = [skill(key, jd_skill_name=name, jd_evidence_spans=[source]) for key, name in (
        ("dsa", "cấu trúc dữ liệu và giải thuật"), ("structures", "cấu trúc dữ liệu"), ("algorithms", "giải thuật"),
    )]
    assert set(requirements_for(rows)) == {"dsa:inferred"}
    rows[-1].jd_evidence_spans.append("Viết thuật toán lập lịch.")
    assert not covered_skill_aliases(rows)


def test_unrelated_skills_in_one_and_clause_remain_separate():
    source = "Có kiến thức PostgreSQL hoặc MySQL và thành thạo Git trong làm việc nhóm."
    database = skill_with_task('database-choice', source, jd_skill_name='PostgreSQL hoặc MySQL')
    database.job_tasks[0].cv_review = TaskEvidenceReview(status='PARTIAL')
    git = skill('git', jd_skill_name='Git', jd_evidence_spans=['- ' + source])
    assert not covered_skill_aliases([database, git])
    assert len(requirements_for([database, git])) == 2


def test_compound_alias_accepts_a_more_precise_source_clause():
    source = "Nắm vững OOP, cấu trúc dữ liệu và giải thuật; sử dụng JavaScript."
    rows = [skill('dsa', jd_skill_name='cấu trúc dữ liệu và giải thuật', jd_evidence_spans=['- ' + source]),
        skill('structures', jd_skill_name='cấu trúc dữ liệu', jd_evidence_spans=[source.split(';')[0] + ';']),
        skill('algorithms', jd_skill_name='giải thuật', jd_evidence_spans=[source.split(';')[0] + ';'])]
    assert set(requirements_for(rows)) == {'dsa:inferred'}


def test_optional_skill_keeps_priority_from_original_jd():
    jd = "Yêu cầu bắt buộc\nSử dụng Java.\nƯu tiên\nĐã tìm hiểu Next.js hoặc NestJS."
    row = skill("nestjs", jd_skill_name="NestJS", jd_evidence_spans=["Đã tìm hiểu Next.js hoặc NestJS."])
    req, = requirements_for([row], VerificationSources(jd_document=jd)).values()
    assert req["requirement_kind"] == "OPTIONAL"


def test_near_duplicate_question_is_rejected_across_criteria(setup):
    _, engine, _ = setup
    initial = start(engine).snapshot
    ctx = engine._question_context(initial, initial.pending_turn.action)
    candidate = Question(**initial.pending_turn.question.model_dump(), mode=initial.pending_turn.mode,
        depth=initial.pending_turn.question_depth, difficulty=initial.pending_turn.question_difficulty,
        evidence_role=initial.pending_turn.evidence_role, variant_id=initial.pending_turn.variant_id)
    ctx["other_questions"] = [{"question": candidate.text}]
    assert any("another criterion" in error for error in validate_question(candidate, ctx).hard_errors)


def test_redis_design_reserve_has_decisive_data_and_options(setup):
    _, engine, _ = setup
    snapshot = start(engine, skills=[skill_with_task("redis", "Thiết kế Redis cache và phân tích đánh đổi.")]).snapshot
    ctx = engine._question_context(snapshot, snapshot.pending_turn.action)
    ctx["required_question_contract"]["mode"] = Mode.DESIGN
    ctx["required_question_contract"]["depth"] = 4
    reserve = deterministic_fallback_question(ctx, skill_name="Redis")
    assert "5 giây" in reserve.text and "PostgreSQL" in reserve.text and "cache-aside" in reserve.text
    assert "chốt đơn" in reserve.text
    assert "với một ví dụ cụ thể" not in reserve.text


@pytest.mark.parametrize("language", ["java", "cpp", "go"])
def test_compiled_reserve_is_a_runnable_problem(setup, monkeypatch, language):
    monkeypatch.setenv("CODE_RUNNER_COMPILED", "true")
    _, engine, _ = setup
    snapshot = start(engine).snapshot
    ctx = engine._question_context(snapshot, snapshot.pending_turn.action)
    ctx.update(require_coding_spec=True, coding_language=language)
    ctx["required_question_contract"].update(mode=Mode.CODING, depth=2)
    question = deterministic_fallback_question(ctx)
    assert question.requires_code and question.coding_spec.language == language
    assert question.coding_spec.sample_tests and question.coding_spec.hidden_tests
    assert "stdin" in question.text
