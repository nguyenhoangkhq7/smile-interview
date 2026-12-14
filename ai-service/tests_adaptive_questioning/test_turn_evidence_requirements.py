"""Ground the next route in the approved question's actual requirements (Pure Calibrated V1)."""
import json

import dspy
import pytest

from adaptive_questioning.evidence.dspy_modules import build_judge_inputs
from adaptive_questioning.evidence.models import Action, RequirementCheck
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import CalibratedReview, DSPyAssessmentProvider
from adaptive_questioning.evidence.requirements import freeze_requirements
from test_calibrated_interview import _reading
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
def test_grounding_fallback_verifies_ungrounded_quotes_via_answer_passages(mode):
    wrong = "Mọi giá trị thiếu đều bằng 0 nên không có sai lệch."
    # Call #1 fails quote grounding ("paraphrased quote" not verbatim) -> triggers VerifyAnswerChecks fallback.
    lm = dspy.utils.DummyLM([
        {
            "reasoning": "Đánh giá câu trả lời về giá trị thiếu.",
            "assessment": {
                "observations": [{
                    "criterion_id": "r:1",
                    "observation": "SUPPORTS",
                    "performance": "AT_TARGET",
                    "rationale": "Có mô tả cách thay thế.",
                    "response_excerpt": "trích dẫn bị paraphrase",
                }],
                "requirement_checks": [check(1, "PRESENT", "trích dẫn bị paraphrase").model_dump()],
                "feedback": "",
            }
        },
        {
            "checks": [{"requirement_id": 1, "status": "INCORRECT", "passage": 1}],
            "rationale": "Chưa xác minh ý nghĩa của giá trị thiếu nên không thể khẳng định như vậy.",
        },
    ])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm, compiled_dir=None).judge(json.dumps({
        "turn": {"mode": mode, "question": {"text": "Vì sao thay dữ liệu thiếu bằng 0?"}, "answer": wrong},
        "assessment_requirements": [{"requirement_id": 1, "check": "Giải thích tác động lên tỷ lệ."}],
    }))
    assert len(lm.history) == 2
    assert result.observations[0].performance == "BELOW"
    assert result.requirement_checks == [check(1, "INCORRECT", wrong)]


def test_single_pass_judge_with_valid_passage_id_skips_second_llm_call():
    sentences = [
        "Lỗi callback tăng trong ca trực của em.",
        "Em đề nghị tạm dừng rollout ở phút thứ tám.",
        "Em báo cho đối tác phạm vi ảnh hưởng của sự cố.",
        "Em chưa xác nhận backlog đã phục hồi.",
    ]
    asks = freeze_requirements([
        "Nêu tình huống.", "Nêu quyết định trong 15 phút đầu.",
        "Nêu thông tin báo đối tác.", "Nêu cách xác minh phục hồi.",
    ])
    lm = dspy.utils.DummyLM([{
        "reasoning": "Ứng viên đã nêu tình huống, hành động và phối hợp nhưng thiếu xác minh phục hồi.",
        "assessment": {
            "observations": [{
                "criterion_id": "incident:1",
                "observation": "UNCLEAR",
                "performance": "UNDETERMINED",
                "rationale": "Đã nêu tạm dừng rollout và báo đối tác, chưa xác minh phục hồi.",
                "unresolved_aspects": ["Nêu cách xác minh phục hồi."],
            }],
            "requirement_checks": [
                {"requirement_id": 1, "status": "PRESENT", "passage_id": 1},
                {"requirement_id": 2, "status": "PRESENT", "passage_id": 2},
                {"requirement_id": 3, "status": "PRESENT", "passage_id": 3},
                {"requirement_id": 4, "status": "MISSING"},
            ],
            "feedback": "",
        }
    }])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm, compiled_dir=None).judge(json.dumps({
        "turn": {"mode": "BEHAVIORAL", "question": {"text": "Bạn đã xử lý sự cố như thế nào?"}, "answer": " ".join(sentences)},
        "assessment_requirements": [item.model_dump() for item in asks],
    }))
    assert len(lm.history) == 1
    assert result.requirement_checks == [
        *(check(i, "PRESENT", sentences[i - 1]) for i in (1, 2, 3)),
        check(4, "MISSING"),
    ]
    assert result.observations[0].performance == "UNDETERMINED"


def test_behavioral_clarification_fallback_receives_original_question():
    answer_text = "Em chưa đo trong ca đó. Em sẽ so backlog với baseline."
    original = "Kể một sự cố bạn đã trực tiếp xử lý và cách bạn xác minh phục hồi."
    lm = dspy.utils.DummyLM([
        {
            "reasoning": "Đánh giá phần làm rõ sự cố.",
            "assessment": {
                "observations": [{
                    "criterion_id": "incident:1",
                    "observation": "SUPPORTS",
                    "performance": "AT_TARGET",
                    "rationale": "Có cách so backlog.",
                    "response_excerpt": "ungrounded paraphrase",
                }],
                "requirement_checks": [check(1, "PRESENT", "ungrounded paraphrase").model_dump(), check(2, "NOT_ASKED").model_dump()],
                "feedback": "",
            }
        },
        {
            "checks": [
                {"requirement_id": 1, "status": "PRESENT", "passage": 2, "evidence_form": "HYPOTHETICAL"},
                {"requirement_id": 2, "status": "NOT_ASKED", "passage": 0},
            ],
            "rationale": "Nêu phương án sẽ làm.",
        },
    ])
    lm.adapter = dspy.JSONAdapter()
    result = DSPyAssessmentProvider(lm=lm, compiled_dir=None).judge(json.dumps({
        "turn": {
            "mode": "BEHAVIORAL",
            "action": "CLARIFY",
            "question": {"text": "Bạn sẽ đo gì?", "evidence_scope": "payment-incident"},
            "answer": answer_text,
        },
        "assessment_requirements": [
            {"requirement_id": 1, "check": "Xác minh phục hồi"},
            {"requirement_id": 2, "check": "Phối hợp với các nhóm"},
        ],
        "prior_turns": [{"question": original, "action": "INITIAL", "evidence_scope": "payment-incident"}],
    }, ensure_ascii=False))
    assert result.requirement_checks == [check(1, "MISSING"), check(2, "NOT_ASKED")]
    assert result.observations[0].performance == "UNDETERMINED"
    verification_prompt = lm.history[1]["messages"]
    assert any("original_question" in message.get("content", "") and original in message["content"]
               for message in verification_prompt)


def test_clarify_closes_only_after_both_grounded_parts_are_proven(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    calls = []
    original = provider.judge
    base_review = provider.review_question

    def judge(context):
        data = json.loads(context)
        calls.append(data)
        result = original(context)
        if data["turn"]["action"] == Action.INITIAL:
            result.requirement_checks = [check(1, "PRESENT", CAUSE), check(2, "MISSING")]
        else:
            result.requirement_checks = [check(1, "MISSING"), check(2, "PRESENT", FIX)]
        return result

    monkeypatch.setattr(
        provider, "review_question",
        lambda ctx: base_review(ctx).model_copy(update={"required_checks": CHECKS}),
    )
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


def test_diagnostic_prompt_omits_harder_anchors(setup, monkeypatch):
    provider, engine, _ = setup
    initial = start(engine).snapshot
    state = next(iter(initial.objectives.values()))
    new_at = "Phân tích triển khai chỉ mục tổng hợp nâng cao."
    state.objective.criteria[0].at_target = new_at
    state.objective.criteria[0].variants[0] = state.objective.criteria[0].variants[0].model_copy(
        update={"expected_evidence": new_at}
    )
    original = provider.judge

    def judge(context):
        fields = build_judge_inputs(context)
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
    lm = dspy.utils.DummyLM([{"review": _reading(2, 2, required_checks=CHECKS).model_dump()}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    reviewed = provider.review_question(json.dumps({
        "question": "Chỉ ra lỗi biên và cách sửa.",
        "variant_contract": {"depth": 2, "difficulty": 2},
    }))
    assert isinstance(reviewed, CalibratedReview)
    assert reviewed.required_checks == CHECKS
    assert len(lm.history) == 1


def test_real_provider_returns_checks_and_numbered_evidence_in_one_grading_call():
    lm = dspy.utils.DummyLM([{
        "reasoning": "Ứng viên nêu đúng lỗi biên nhưng thiếu cách sửa.",
        "assessment": {
            "observations": [{
                "criterion_id": "c1",
                "observation": "UNCLEAR",
                "performance": "UNDETERMINED",
                "rationale": "Thiếu cách sửa.",
                "unresolved_aspects": [CHECKS[1]],
            }],
            "requirement_checks": [
                {"requirement_id": 1, "status": "PRESENT", "passage_id": 1},
                {"requirement_id": 2, "status": "MISSING"},
            ],
            "feedback": "",
        }
    }])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    context = {
        "turn": {"answer": CAUSE},
        "answer_lines": [{"line": 1, "text": CAUSE}],
        "assessment_requirements": [part.model_dump(mode="json") for part in freeze_requirements(CHECKS)],
    }
    assert CAUSE in build_judge_inputs(json.dumps(context))["candidate_answer"]
    result = provider.judge(json.dumps(context))
    assert [(part.requirement_id, part.status) for part in result.requirement_checks] == [(1, "PRESENT"), (2, "MISSING")]
    assert result.requirement_checks[0].response_excerpt == CAUSE
    assert len(lm.history) == 1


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
        "assessment": {
            "observations": [{
                "criterion_id": "kafka:1", "observation": "SUPPORTS", "performance": "AT_TARGET",
                "rationale": "Nêu đúng khóa.", "response_excerpt": answer_text,
            }],
            "requirement_checks": [check(i, "PRESENT", answer_text).model_dump() for i in (1, 2)],
        },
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
