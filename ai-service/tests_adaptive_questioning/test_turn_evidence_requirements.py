"""Ground the next route in the approved question's actual requirements."""
import json

import dspy
import pytest

from adaptive_questioning.evidence.dspy_modules import build_judge_stage1_inputs
from adaptive_questioning.evidence.models import Action, RequirementCheck
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import AlignmentReviewWithChecks, DSPyAssessmentProvider
from adaptive_questioning.evidence.requirements import freeze_requirements
from test_evidence_workflow import answer, setup, skill, start


CHECKS = ["Chỉ ra lỗi so sánh ở giá trị biên.", "Đề xuất một cách sửa chính xác."]
CAUSE = "Điều kiện lớn hơn đã loại nhầm giá trị biên."
FIX = "Em đổi điều kiện thành lớn hơn hoặc bằng."


def check(index, status, excerpt=""):
    return RequirementCheck(requirement_id=index, status=status, response_excerpt=excerpt)


def test_wrong_statistical_claim_is_not_promoted_by_all_present_checks(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    snapshot = start(engine, max_questions=1).snapshot
    snapshot.pending_turn.evidence_requirements = freeze_requirements(["Giải thích tác động của dữ liệu thiếu."])
    wrong = "Thay mọi NA bằng 0 luôn cho tỷ lệ không lệch."
    original = provider.judge
    def judge(context):
        result = original(context)
        retry = "validation_error" in json.loads(context)
        result.requirement_checks = [check(1, "INCORRECT" if retry else "PRESENT", wrong)]
        return result
    monkeypatch.setattr(provider, "judge", judge)
    judged = answer(engine, snapshot, wrong).snapshot.turns[-1].judgment
    assert judged.observations[0].performance == "BELOW"
    assert judged.requirement_checks[0].status == "INCORRECT"


@pytest.mark.parametrize("mode", ["TECHNICAL_EXPLANATION", "DESIGN", "DEBUGGING"])
def test_technical_verifier_checks_a_proposed_pass_against_the_original_passage(mode):
    wrong = "Mọi giá trị thiếu đều bằng 0 nên không có sai lệch."
    lm = dspy.utils.DummyLM([{"reasoning": "Có đề xuất xử lý.", "assessment": {"observations": [{
        "criterion_id": "r:1", "observation": "SUPPORTS", "performance": "AT_TARGET",
        "rationale": "Có mô tả cách thay thế.", "response_excerpt": wrong,
    }]}, "requirement_checks": [check(1, "PRESENT", wrong).model_dump()]},
        {"checks": [{"requirement_id": 1, "status": "INCORRECT", "passage": 1}],
         "rationale": "Chưa xác minh ý nghĩa của giá trị thiếu nên không thể khẳng định như vậy."}])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm).judge(json.dumps({
        "turn": {"mode": mode, "question": {"text": "Vì sao thay dữ liệu thiếu bằng 0?"}, "answer": wrong},
        "assessment_requirements": [{"requirement_id": 1, "check": "Giải thích tác động lên tỷ lệ."}],
    }))
    assert result.observations[0].performance == "BELOW"
    assert result.requirement_checks == [check(1, "INCORRECT", wrong)]


def test_review_recovers_grounded_actions_without_passing_an_unverified_result():
    sentences = [
        "Lỗi callback tăng trong ca trực của em.",
        "Em đề nghị tạm dừng rollout ở phút thứ tám.",
        "Em báo cho đối tác phạm vi ảnh hưởng của sự cố.",
        "Em chưa xác nhận backlog đã phục hồi.",
    ]
    asks = freeze_requirements(["Nêu tình huống.", "Nêu quyết định trong 15 phút đầu.",
                                "Nêu thông tin báo đối tác.", "Nêu cách xác minh phục hồi."])
    lm = dspy.utils.DummyLM([{
        "reasoning": "Một kết quả còn thiếu.",
        "assessment": {"observations": [{
            "criterion_id": "incident:1", "observation": "UNCLEAR", "performance": "UNDETERMINED",
            "rationale": "Đã nêu tạm dừng rollout và báo đối tác, chưa xác minh phục hồi.",
        }]},
        "requirement_checks": [check(1, "PRESENT", sentences[0]).model_dump(),
                               *(check(i, "MISSING").model_dump() for i in (2, 3, 4))],
    }, {
        "checks": [{"requirement_id": i, "status": "PRESENT" if i < 4 else "MISSING",
                    "passage": i if i < 4 else 0} for i in (1, 2, 3, 4)],
        "rationale": "Có hành động và thông báo cụ thể. Chưa xác minh phục hồi.",
    }])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm).judge(json.dumps({
        "turn": {"mode": "BEHAVIORAL", "question": {"text": "Bạn đã xử lý sự cố như thế nào?"},
                 "answer": " ".join(sentences)},
        "assessment_requirements": [item.model_dump() for item in asks],
    }))
    assert result.requirement_checks == [*(check(i, "PRESENT", sentences[i - 1]) for i in (1, 2, 3)),
                                         check(4, "MISSING")]
    assert result.observations[0].performance == "UNDETERMINED"


def test_behavioral_clarification_checks_the_original_past_experience_question():
    answer_text = "Em chưa đo trong ca đó. Em sẽ so backlog với baseline."
    original = "Kể một sự cố bạn đã trực tiếp xử lý và cách bạn xác minh phục hồi."
    lm = dspy.utils.DummyLM([{
        "reasoning": "Có giải thích cách sẽ đo.",
        "assessment": {"observations": [{
            "criterion_id": "incident:1", "observation": "SUPPORTS", "performance": "AT_TARGET",
            "rationale": "Có cách so backlog.", "response_excerpt": answer_text,
        }]},
        "requirement_checks": [check(1, "PRESENT", answer_text).model_dump(), check(2, "NOT_ASKED").model_dump()],
    }, {
        "checks": [{"requirement_id": 1, "status": "PRESENT", "passage": 2, "evidence_form": "HYPOTHETICAL"}],
        "rationale": "Nêu phương án sẽ làm.",
    }])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm).judge(json.dumps({
        "turn": {"mode": "BEHAVIORAL", "action": "CLARIFY", "clarification_requirement_id": 1,
                 "question": {"text": "Bạn sẽ đo gì?", "evidence_scope": "payment-incident"},
                 "answer": answer_text},
        "assessment_requirements": [{"requirement_id": 1, "check": "Xác minh phục hồi"},
                                    {"requirement_id": 2, "check": "Phối hợp với các nhóm"}],
        "prior_turns": [{"question": original, "action": "INITIAL", "evidence_scope": "payment-incident"}],
    }, ensure_ascii=False))
    assert result.requirement_checks == [check(1, "MISSING"), check(2, "NOT_ASKED")]
    assert result.observations[0].performance == "UNDETERMINED"
    verification_prompt = lm.history[1]["messages"]
    assert any("original_question" in message.get("content", "") and original in message["content"]
               for message in verification_prompt)


def test_clarify_closes_only_after_both_grounded_parts_are_proven(setup, monkeypatch):
    provider, engine, _ = setup
    calls = []
    original = provider.judge

    def judge(context):
        data = json.loads(context)
        calls.append(data)
        result = original(context)
        if data["turn"]["action"] == Action.INITIAL:
            result.requirement_checks = [check(1, "PRESENT", CAUSE), check(2, "MISSING")]
        else:
            result.requirement_checks = [check(1, "MISSING"), check(2, "PRESENT", FIX)]
        return result

    monkeypatch.setattr(provider, "review_question", lambda _: AlignmentReviewWithChecks(
        verdict="ALIGNED", required_checks=CHECKS,
    ))
    monkeypatch.setattr(provider, "judge", judge)
    first = start(engine)
    requirements = freeze_requirements(CHECKS)
    assert first.snapshot.pending_turn.evidence_requirements == requirements
    assert "evidence_requirements" not in first.public.pending_turn.model_dump()

    partial = answer(engine, first.snapshot, CAUSE)
    observation = partial.snapshot.turns[-1].judgment.observations[0]
    assert observation.performance == "UNDETERMINED"
    assert observation.unresolved_aspects == [CHECKS[1]]
    assert partial.snapshot.pending_turn.action == Action.CLARIFY
    assert partial.snapshot.pending_turn.evidence_requirements == requirements

    complete = answer(engine, partial.snapshot, FIX)
    assert calls[1]["prior_demonstrated_requirements"] == [1]
    assert complete.snapshot.turns[-1].judgment.requirement_checks[0].status == "NOT_ASKED"
    assert complete.snapshot.turns[-1].judgment.observations[0].performance == "AT_TARGET"
    assert complete.snapshot.is_finished
    assert len(calls) == 2


@pytest.mark.parametrize("checks", [
    [check(1, "MISSING")],
    [check(1, "INCORRECT", "Không có trong câu trả lời")],
    [check(1, "PRESENT", CAUSE), check(1, "PRESENT", CAUSE)],
])
def test_unproved_or_unrelated_claim_cannot_drive_a_below_grade(setup, monkeypatch, checks):
    provider, engine, _ = setup
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    original = provider.judge

    def judge(context):
        result = original(context)
        result.requirement_checks = checks
        return result

    monkeypatch.setattr(provider, "judge", judge)
    result = answer(engine, start(engine).snapshot, CAUSE)
    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert result.snapshot.turns[-1].judgment.observations[0].performance == "UNDETERMINED"


def test_missing_checks_get_a_stable_identity_even_when_model_rephrases_gaps(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.judge
    variations = iter(["thiếu phân tích", "thiếu chi tiết", "thiếu phần giải thích"])

    def judge(context):
        result = original(context)
        result.observations[0].unresolved_aspects = [next(variations)]
        result.requirement_checks = [check(1, "MISSING")]
        return result

    monkeypatch.setattr(provider, "judge", judge)
    result = start(engine)
    for _ in range(3):
        result = answer(engine, result.snapshot, "Em chưa nghĩ ra ví dụ phù hợp cho tình huống này.")
    assert result.snapshot.is_finished
    state = next(iter(result.snapshot.objectives.values()))
    assert state.stop_reason == "NO_PROGRESS"


def test_benefit_question_reports_unasked_implementation_without_losing_credit(setup, monkeypatch):
    provider, engine, _ = setup
    snapshot = start(engine, max_questions=1).snapshot
    snapshot.pending_turn.question.text = "Cách tổ chức này giúp ích gì trong tình huống trên?"
    snapshot.pending_turn.evidence_requirements = freeze_requirements(["Mô tả lợi ích.", "Nêu các bước triển khai."])
    original = provider.judge

    def judge(context):
        result = original(context)
        result.requirement_checks = [check(1, "PRESENT", CAUSE), check(2, "MISSING")]
        return result

    monkeypatch.setattr(provider, "judge", judge)
    review = answer(engine, snapshot, CAUSE).public.report.turn_reviews[0]
    assert [(p.status, p.excerpt) for p in review.answer_points] == [("PRESENT", CAUSE), ("NOT_ASKED", "")]
    assert review.follow_up_status == "NOT_ASKED"


def test_partial_correction_reuses_the_answered_case_and_only_quotes_the_error(setup, monkeypatch):
    provider, engine, _ = setup
    task = {"description": "Giải thích thao tác SQL.", "required_level": 2, "evidence_spans": ["Giải thích thao tác SQL."]}
    snapshot = start(engine, [skill(job_tasks=[task])]).snapshot
    snapshot.pending_turn.evidence_requirements = freeze_requirements(CHECKS)
    original = provider.judge

    def judge(context):
        result = original(context)
        result.requirement_checks = [check(1, "PRESENT", "id = 7"), check(2, "INCORRECT", "stock = 10")]
        return result

    monkeypatch.setattr(provider, "judge", judge)
    response = answer(engine, snapshot, "id = 7 và stock = 10")
    probe = response.snapshot.pending_turn
    assert probe.action == Action.CLARIFY
    assert probe.question.evidence_scope == snapshot.pending_turn.question.evidence_scope
    assert "stock = 10" in probe.question.text
    assert "id = 7" not in probe.question.text


def test_concrete_scenario_can_satisfy_anchor_even_when_old_question_asks_for_code(setup, monkeypatch):
    provider, engine, _ = setup
    task = {"description": "Giải thích khái niệm OOP.", "required_level": 2, "evidence_spans": ["Giải thích khái niệm OOP."]}
    snapshot = start(engine, [skill("oop", job_tasks=[task])], max_questions=1).snapshot
    state = next(iter(snapshot.objectives.values()))
    state.objective.criteria[0].at_target = "Giải thích khái niệm bằng ví dụ mã hoặc tình huống thực tế."
    original = provider.judge
    requests = []

    def judge(context):
        requests.append(json.loads(context))
        result = original(context)
        if len(requests) == 1:
            result.observations[0].unresolved_aspects = ["Thiếu đoạn mã minh họa"]
        else:
            result.requirement_checks = [check(1, "PRESENT", CAUSE)]
        return result

    monkeypatch.setattr(provider, "judge", judge)
    response = answer(engine, snapshot, CAUSE)
    assert len(requests) == 2
    assert "code-OR-scenario" in requests[1]["validation_error"]
    assert response.public.report.turn_reviews[0].answer_points[0].status == "PRESENT"


def test_technical_claim_about_another_mobile_platform_is_missing_evidence(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    first = start(engine).snapshot
    first.pending_turn.question.text = "JD ghi “Android hoặc iOS”. Hãy dùng SwiftUI để hiển thị danh sách."
    response = "Em dùng Jetpack Compose và LazyColumn để hiển thị danh sách trên Android."
    original = provider.judge

    def judge(context):
        result = original(context)
        result.requirement_checks = [check(1, "INCORRECT", response)]
        return result

    monkeypatch.setattr(provider, "judge", judge)
    result = answer(engine, first, response)
    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert result.snapshot.turns[-1].judgment.observations[0].observation == "NO_EVIDENCE"


def test_diagnostic_prompt_omits_harder_anchors(setup, monkeypatch):
    provider, engine, _ = setup
    initial = start(engine).snapshot
    state = next(iter(initial.objectives.values()))
    state.objective.criteria[0].at_target = "Phân tích triển khai chỉ mục tổng hợp nâng cao."
    original = provider.judge

    def judge(context):
        fields = build_judge_stage1_inputs(context)
        assert "chỉ mục tổng hợp" not in fields["rubric_criterion"]
        assert "required_answer_checks" in fields["turn_context"]
        result = original(context)
        result.requirement_checks = [check(1, "PRESENT", CAUSE)]
        return result

    easier = answer(engine, initial, "Em chưa biết.")
    assert easier.snapshot.pending_turn.action == Action.EASIER
    monkeypatch.setattr(provider, "judge", judge)
    recovered = answer(engine, easier.snapshot, CAUSE)
    assert recovered.snapshot.pending_turn.action == Action.FOLLOW_UP
    assert recovered.snapshot.pending_turn.question_depth == initial.pending_turn.question_depth


def test_real_provider_extracts_question_requirements_in_one_review_call():
    lm = dspy.utils.DummyLM([{"review": {"verdict": "ALIGNED", "reason": "", "required_checks": CHECKS}}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    reviewed = provider.review_question(json.dumps({"question": "Chỉ ra lỗi biên và cách sửa.",
                                                    "request_required_checks": True}))
    assert reviewed.required_checks == CHECKS
    assert len(lm.history) == 1


def test_real_provider_returns_checks_and_numbered_evidence_in_one_grading_call():
    lm = dspy.utils.DummyLM([{"reasoning": "Còn thiếu cách sửa.", "assessment": {"observations": [{
        "criterion_id": "c1", "observation": "UNCLEAR", "performance": "UNDETERMINED", "rationale": "Thiếu cách sửa.",
    }]}, "requirement_checks": [{"requirement_id": 1, "status": "PRESENT", "response_line_range": [1, 1]},
                                {"requirement_id": 2, "status": "MISSING"}]}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    context = {"turn": {"answer": CAUSE}, "answer_lines": [{"line": 1, "text": CAUSE}],
               "assessment_requirements": [part.model_dump(mode="json") for part in freeze_requirements(CHECKS)]}
    assert "1: " + CAUSE in build_judge_stage1_inputs(json.dumps(context))["candidate_answer"]
    result = provider.judge(json.dumps(context))
    assert [(part.requirement_id, part.status) for part in result.requirement_checks] == [(1, "PRESENT"), (2, "MISSING")]
    assert result.requirement_checks[0].response_line_range == (1, 1)
    assert len(lm.history) == 1


def test_verified_technical_anchor_routes_to_extension(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=True)
    initial = start(engine).snapshot
    state = next(iter(initial.objectives.values()))
    state.objective.extension_depth = state.objective.target_depth + 1
    criterion_id = initial.pending_turn.question.criterion_ids[0]
    lm = dspy.utils.DummyLM([{"reasoning": "Đã chứng minh mốc hỏi.", "assessment": {"observations": [{
        "criterion_id": criterion_id, "observation": "SUPPORTS", "performance": "AT_TARGET",
        "rationale": "Ứng viên chỉ ra đúng lỗi so sánh.", "response_line_range": [1, 1],
    }]}, "clarification_draft": ""}, {"checks": [{"requirement_id": 1, "status": "PRESENT", "passage": 1}],
                                    "rationale": "Ứng viên chỉ ra đúng lỗi so sánh."}])
    lm.adapter = dspy.JSONAdapter()
    grading_provider = DSPyAssessmentProvider(lm=lm)

    def judge(context):
        fields = json.loads(build_judge_stage1_inputs(context)["turn_context"])
        assert fields["active_anchor"] == state.objective.criteria[0].at_target
        assert "required_answer_checks" not in fields
        return grading_provider.judge(context)

    monkeypatch.setattr(provider, "judge", judge)
    result = answer(engine, initial, CAUSE).snapshot
    judgment = result.turns[-1].judgment
    assert judgment.requirement_checks == [check(1, "PRESENT", CAUSE)]
    assert not judgment.observations[0].unresolved_aspects
    assert result.pending_turn.action == Action.DEEPER
    assert result.pending_turn.question_depth == state.objective.extension_depth
    assert len(lm.history) == 2


def test_single_anchor_clarification_keeps_the_specific_missing_detail(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.judge

    def judge(context):
        judgment = original(context)
        judgment.requirement_checks = [check(1, "MISSING")]
        judgment.observations[0].unresolved_aspects = [CHECKS[1]]
        return judgment

    monkeypatch.setattr(provider, "judge", judge)
    result = answer(engine, start(engine).snapshot, CAUSE).snapshot
    assert result.turns[-1].judgment.observations[0].unresolved_aspects == [CHECKS[1]]
    assert result.pending_turn.action == Action.CLARIFY

def test_simulation_earns_technical_credit_without_certifying_experience(setup):
    from adaptive_questioning.evidence.coverage_policy import production_check
    from adaptive_questioning.evidence.models import Mode, SessionCoaching

    _, engine, _ = setup
    result = start(engine, [skill("kafka")])
    turn = result.snapshot.pending_turn
    state = result.snapshot.objectives[turn.objective_id]
    state.objective.jd_evidence_spans = ["Production experience with Apache Kafka."]
    turn.mode = Mode.TECHNICAL_EXPLANATION
    turn.evidence_requirements = freeze_requirements(["Chọn khóa theo đơn hàng."])
    assert production_check(turn, state) == production_check(turn, state) == 2
    answer_text = "Em sẽ chọn orderId làm khóa."
    lm = dspy.utils.DummyLM([{
        "reasoning": "Nêu đúng khóa.",
        "assessment": {"observations": [{
            "criterion_id": "kafka:1", "observation": "SUPPORTS", "performance": "AT_TARGET",
            "rationale": "Nêu đúng khóa.", "response_excerpt": answer_text,
        }]},
        "requirement_checks": [check(i, "PRESENT", answer_text).model_dump() for i in (1, 2)],
    }, {
        "checks": [{"requirement_id": i, "status": "PRESENT", "passage": 1,
                    "evidence_form": "HYPOTHETICAL"} for i in (1, 2)],
        "rationale": "Nêu phương án giả định.",
    }])
    lm.adapter = dspy.JSONAdapter()
    judgment = DSPyAssessmentProvider(lm=lm).judge(json.dumps({
        "turn": {"mode": turn.mode, "question": {"text": "Bạn sẽ chọn khóa nào?"}, "answer": answer_text},
        "assessment_requirements": [item.model_dump() for item in turn.evidence_requirements],
        "requires_actual_experience": True, "production_requirement_id": 2,
    }))
    assert [c.status for c in judgment.requirement_checks] == ["PRESENT", "MISSING"]
    assert judgment.observations[0].performance == "UNDETERMINED"
    assert "kiến thức kỹ thuật" in judgment.observations[0].rationale
    assert SessionCoaching(overall_summary="SQL AT_TARGET").overall_summary == "SQL đạt yêu cầu"
