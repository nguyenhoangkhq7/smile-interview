"""Verify hard vs soft question validation tiering and safe fallback behavior."""
import json
import logging

import dspy
import pytest

from adaptive_questioning.evidence.errors import QuestionUnavailableError
from adaptive_questioning.evidence.dspy_modules import build_question_inputs
from adaptive_questioning.evidence.models import Action, JobTask, Mode, Question
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, _judge_reasoning_effort
from adaptive_questioning.evidence.question_validation import (
    VOICE_MAX_WORDS, VOICE_SOFT_MAX_WORDS, single_question, validate_question,
)
from test_evidence_workflow import answer, setup, skill, start


def test_validate_question_splits_hard_and_soft_errors():
    contract = {"mode": Mode.DEBUGGING, "depth": 2, "criterion_ids": ["c1"]}
    soft_voice = Question(
        text=" ".join(["API"] * VOICE_MAX_WORDS + ["chậm?"]),
        criterion_ids=["c1"], mode=Mode.DEBUGGING, depth=2, evidence_scope="slow-api",
    )
    outcome = validate_question(soft_voice, {"required_question_contract": contract, "interaction_mode": "VOICE"})
    assert outcome.hard_errors == []
    assert len(outcome.soft_errors) == 1

    hard_voice = Question(
        text=" ".join(["API"] * VOICE_SOFT_MAX_WORDS + ["chậm?"]),
        criterion_ids=["c1"], mode=Mode.DEBUGGING, depth=2, evidence_scope="slow-api",
    )
    hard_outcome = validate_question(hard_voice, {"required_question_contract": contract, "interaction_mode": "VOICE"})
    assert len(hard_outcome.hard_errors) == 1
    assert hard_outcome.soft_errors == []


def test_easier_wrong_depth_never_soft_falls_back(setup, monkeypatch, caplog):
    provider, engine, _ = setup
    first = start(engine)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    reviews = []

    def persistent_soft_warning(context):
        reviews.append(json.loads(context)["question"])
        return {"verdict": "WRONG_DEPTH", "reason": "Câu chẩn đoán hơi sát target."}

    monkeypatch.setattr(provider, "review_question", persistent_soft_warning)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"), pytest.raises(QuestionUnavailableError):
        answer(engine, first.snapshot)
    assert len(reviews) == 3
    assert "interview.question.soft_fallback" not in caplog.text


def test_clarify_insufficient_evidence_requires_an_approved_replacement(setup, monkeypatch):
    provider, engine, _ = setup
    first = start(engine)
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    reviews = []

    def review(context):
        reviews.append(json.loads(context)["question"])
        if len(reviews) == 3:
            return "ALIGNED"
        return {"verdict": "INSUFFICIENT_EVIDENCE", "reason": "Lặp lại mục tiêu của câu trước."}

    monkeypatch.setattr(provider, "review_question", review)
    second = answer(engine, first.snapshot)

    assert second.snapshot.pending_turn is not None
    assert second.snapshot.pending_turn.action == Action.CLARIFY
    assert len(reviews) == 3
    assert second.snapshot.pending_turn.question.text == reviews[-1]


@pytest.mark.parametrize("verdict", ["WRONG_DEPTH", "MULTIPLE_TASKS"])
def test_followup_rejects_scope_violations_instead_of_using_soft_fallback(setup, monkeypatch, verdict):
    provider, engine, _ = setup
    provider.criterion_count = 2
    first = start(engine)
    reviews = []

    def review(context):
        reviews.append(json.loads(context))
        return verdict

    monkeypatch.setattr(provider, "review_question", review)
    with pytest.raises(QuestionUnavailableError):
        answer(engine, first.snapshot)
    assert [item["action"] for item in reviews] == ["FOLLOW_UP"] * 3
    assert all("above_target" not in item["criterion"] for item in reviews)


def test_only_extension_generation_receives_the_higher_anchor():
    objective = {"target_depth": 3, "extension_depth": 4, "criteria": [
        {"criterion_id": "x:c1", "at_target": "mốc L3", "above_target": "đánh đổi L4"},
    ]}
    for action in (Action.FOLLOW_UP, Action.VERIFY, Action.DEEPER):
        payload = {"action": action, "objective": objective}
        _, fields = build_question_inputs(json.dumps(payload))
        target = json.loads(fields["target_criterion"])
        assert ("above_target" in target["criteria"][0]) == (action == Action.DEEPER)


def test_result_and_query_change_are_separate_tasks():
    assert not single_question("Hai nhóm NULL cho kết quả gì và bạn có đổi truy vấn không?")
    assert single_question("Hai nhóm NULL cho kết quả gì và vì sao?")


@pytest.mark.parametrize(("question_text", "valid"), [
    ("Bạn sẽ cấp IAM role những quyền S3 và PostgreSQL cụ thể nào?", False),
    ("Bạn sẽ cấp quyền PostgreSQL cụ thể nào cho job nạp dữ liệu?", False),
    ("Job nạp dữ liệu từ S3 vào PostgreSQL. Bạn sẽ giới hạn quyền đọc theo prefix S3 như thế nào?", True),
])
def test_s3_access_questions_only_grade_the_scoped_resource(question_text, valid):
    contract = {"mode": Mode.TECHNICAL_EXPLANATION, "depth": 2, "criterion_ids": ["s3:1"]}
    ctx = {"required_question_contract": contract, "objective": {"skill_id": "s3", "criteria": [
        {"description": "Explain how least privilege applies to the ingestion prefix."},
    ]}}
    question = Question(text=question_text, evidence_scope="ingestion", **contract)
    assert (not validate_question(question, ctx).hard_errors) == valid


@pytest.mark.parametrize("text", [
    "So sánh kết quả khi dùng `WHERE` và `HAVING` cho tổng của từng nhóm.",
    "Bạn chọn (A) lọc từng đơn, hay (B) lọc trên tổng của cả nhóm?",
])
def test_easier_probe_cannot_supply_the_method_or_labeled_answers(text):
    contract = {"mode": Mode.TECHNICAL_EXPLANATION, "depth": 1, "criterion_ids": ["c1"]}
    question = Question(text=text, criterion_ids=["c1"], mode=Mode.TECHNICAL_EXPLANATION,
                        depth=1, evidence_scope="sales")
    context = {"action": Action.EASIER, "required_question_contract": contract,
               "answer_terms_to_withhold": ["having"]}
    assert validate_question(question, context).hard_errors


def test_native_ui_task_respects_the_selected_platform_when_jd_allows_both():
    contract = {"mode": Mode.CODING, "depth": 2, "criterion_ids": ["c1"]}
    context = {"required_question_contract": contract, "objective": {"criteria": [
        {"description": "Hiển thị danh sách.", "expected_evidence": "Dùng SwiftUI hoặc UIKit."},
    ]}}
    question = Question(
        text="JD chấp nhận iOS hoặc Android. Hãy viết Adapter cho RecyclerView hiển thị tên.",
        criterion_ids=["c1"], mode=Mode.CODING, depth=2, evidence_scope="list-view",
    )
    assert validate_question(question, context).hard_errors
    accepted = question.model_copy(update={"text": "JD chấp nhận iOS hoặc Android. "
                                                  "Hãy viết một View SwiftUI hiển thị tên."})
    assert not validate_question(accepted, context).hard_errors


def test_exhausted_clarification_can_use_a_fresh_case_at_the_same_depth(setup, monkeypatch):
    provider, engine, _ = setup
    description = "Explain what a database transaction does"
    task = JobTask(description=description, evidence_spans=[description], required_level=2)
    first = start(engine, [skill(job_tasks=[task])])
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    reviews = []

    def review(context):
        data = json.loads(context)
        reviews.append(data)
        if data["action"] == "CLARIFY":
            return "INSUFFICIENT_EVIDENCE"
        assert data["source_questions"] == [first.snapshot.pending_turn.question.text]
        return "ALIGNED"

    original = provider.question

    def draft(context):
        question = original(context)
        if json.loads(context)["action"] == "FOLLOW_UP":
            question.evidence_scope = "fresh-scenario"
            question.text = "Nếu lần ghi thứ hai thất bại, giao dịch có giữ bản ghi đầu tiên không?"
        return question

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", review)
    result = answer(engine, first.snapshot).snapshot
    assert [item["action"] for item in reviews] == ["CLARIFY"] * 3 + ["FOLLOW_UP"]
    assert result.pending_turn.action == Action.FOLLOW_UP
    assert result.pending_turn.question_depth == first.snapshot.pending_turn.question_depth
    assert result.pending_turn.question.criterion_ids == first.snapshot.pending_turn.question.criterion_ids
    assert result.pending_turn.question.evidence_scope == "fresh-scenario"


@pytest.mark.parametrize("verdict", ["GIVES_SOLUTION", "UNANSWERABLE", "WRONG_SKILL"])
def test_hard_alignment_verdicts_never_soft_fallback(setup, monkeypatch, verdict):
    provider, engine, _ = setup
    first = start(engine)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    monkeypatch.setattr(provider, "review_question", lambda _: {"verdict": verdict, "reason": "Lỗi nghiêm trọng"})
    with pytest.raises(QuestionUnavailableError):
        answer(engine, first.snapshot)


def test_soft_validation_fallback_still_runs_safety_review(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    draft_count = 0

    def slightly_long_voice(context):
        nonlocal draft_count
        draft_count += 1
        q = original(context)
        q.text = " ".join(["Hệ", "thống"] * 47 + [f"câu_{draft_count}?"])
        return q

    reviews = []
    monkeypatch.setattr(provider, "question", slightly_long_voice)
    monkeypatch.setattr(provider, "review_question", lambda ctx: (reviews.append(ctx), "ALIGNED")[1])
    result = start(engine, interaction_mode="VOICE")

    assert result.snapshot.pending_turn is not None
    assert draft_count == 3
    assert len(reviews) == 1

    # If the unreviewed soft candidate violates a hard alignment verdict, it must still be rejected.
    monkeypatch.setattr(provider, "review_question", lambda _: "GIVES_SOLUTION")
    with pytest.raises(QuestionUnavailableError):
        start(engine, interaction_mode="VOICE")


@pytest.mark.parametrize("verdict", ["WRONG_DEPTH", "INSUFFICIENT_EVIDENCE"])
def test_diagnostic_format_fallback_cannot_bypass_content_rejection(setup, monkeypatch, verdict):
    provider, engine, _ = setup
    first = start(engine, interaction_mode="VOICE")
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.question

    def draft(context):
        question = original(context)
        question.text = " ".join(["Hệ", "thống"] * 47 + [question.text])
        return question

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", lambda _: verdict)
    with pytest.raises(QuestionUnavailableError):
        answer(engine, first.snapshot)


def test_judge_reasoning_effort_env_configuration(monkeypatch):
    monkeypatch.delenv("OPENROUTER_JUDGE_REASONING_EFFORT", raising=False)
    assert _judge_reasoning_effort() == "none"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "low")
    assert _judge_reasoning_effort() == "low"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "invalid-tier")
    assert _judge_reasoning_effort() == "none"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "low")
    lm = dspy.LM("openai/gpt-4o-mini", api_key="test-key")
    provider = DSPyAssessmentProvider(lm=lm)
    assert provider.judge_lm.kwargs["extra_body"] == {"reasoning": {"effort": "low"}}


def test_compiled_modules_include_aligned_diagnostic_reviews_and_easier_demo():
    from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR, load_all_compiled_modules

    q_mod, _, a_mod, _ = load_all_compiled_modules(DEFAULT_COMPILED_DIR)
    diagnostic_actions = [json.loads(d["question_contract"])["action"] for d in q_mod.diagnostic.predict.demos]
    assert "ASK_EASIER" in diagnostic_actions
    assert "CLARIFY" in diagnostic_actions

    alignment_pairs = [
        (d["review"]["verdict"], json.loads(d["context"]).get("action"))
        for d in a_mod.demos
    ]
    assert sum(1 for verdict, _ in alignment_pairs if verdict == "ALIGNED") >= 2
    assert ("ALIGNED", "ASK_EASIER") in alignment_pairs
    assert ("ALIGNED", "CLARIFY") in alignment_pairs


def test_deferred_respond_prewarms_next_question_without_duplicate_generation(setup, monkeypatch):
    from adaptive_questioning.evidence.models import NextQuestionRequest, TransitionRequest
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow

    provider, _, _ = setup
    engine = EvidenceWorkflow(provider, prewarm_q1=True)
    first = start(engine)
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"

    calls = []
    original_question = provider.question

    def counted_question(context):
        calls.append(json.loads(context)["action"])
        return original_question(context)

    monkeypatch.setattr(provider, "question", counted_question)
    graded = engine.respond(TransitionRequest(
        snapshot=first.snapshot,
        turn_id=first.snapshot.pending_turn.turn_id,
        expected_state_version=first.snapshot.state_version,
        candidate_response="Em sẽ tối ưu truy vấn.",
        defer_question=True,
    ))
    assert graded.public.awaiting_question is True
    assert graded.snapshot.pending_turn is None

    loaded = engine.next_question(NextQuestionRequest(
        snapshot=graded.snapshot,
        expected_state_version=graded.snapshot.state_version,
    ))
    assert loaded.public.awaiting_question is False
    assert loaded.snapshot.pending_turn is not None
    assert loaded.snapshot.pending_turn.action == Action.CLARIFY
    assert calls == ["CLARIFY"]


def test_prepared_easier_question_is_reused_only_for_the_matching_action(setup, monkeypatch):
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow

    provider, _, _ = setup
    engine = EvidenceWorkflow(provider, prewarm_q1=True)
    description = "Write a Python function grouping IDs"
    task = JobTask(description=description, evidence_spans=[description], required_level=2)
    reviews = []
    original = provider.question

    def draft(context):
        question = original(context)
        if json.loads(context)["action"] == "ASK_EASIER":
            question.text = "Trong Python, khóa của một dict có vai trò gì khi phân nhóm?"
        return question

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", lambda ctx: (reviews.append(json.loads(ctx)), "ALIGNED")[1])
    first = start(engine, [skill("python", job_tasks=[task])]).snapshot
    key = (first.session_id, first.pending_turn.turn_id)
    prepared = engine._prewarmed_easier[key][1].result(timeout=5)
    assert prepared and [review["action"] for review in reviews] == ["INITIAL", "ASK_EASIER"]
    second = answer(engine, first, "Em chưa từng làm phần này và chưa nghĩ ra cách trả lời.").snapshot
    assert second.pending_turn.action == Action.EASIER
    assert second.pending_turn.question.text == prepared.text
    assert len(reviews) == 2
    assert key not in engine._prewarmed_easier


def test_prewarmed_next_failure_surfaces_once_and_allows_fresh_manual_retry(setup, monkeypatch):
    from adaptive_questioning.evidence.models import NextQuestionRequest, TransitionRequest
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow

    provider, _, _ = setup
    engine = EvidenceWorkflow(provider, prewarm_q1=True)
    first = start(engine)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"

    q_calls = 0
    original_question = provider.question

    def counted_question(context):
        nonlocal q_calls
        q_calls += 1
        return original_question(context)

    review_mode = {"fail": True}
    monkeypatch.setattr(provider, "question", counted_question)
    monkeypatch.setattr(
        provider,
        "review_question",
        lambda _: {"verdict": "WRONG_SKILL", "reason": "Lỗi"} if review_mode["fail"] else {"verdict": "ALIGNED", "reason": ""},
    )

    graded = engine.respond(TransitionRequest(
        snapshot=first.snapshot,
        turn_id=first.snapshot.pending_turn.turn_id,
        expected_state_version=first.snapshot.state_version,
        candidate_response="Sai rồi.",
        defer_question=True,
    ))
    with pytest.raises(QuestionUnavailableError):
        engine.next_question(NextQuestionRequest(
            snapshot=graded.snapshot,
            expected_state_version=graded.snapshot.state_version,
        ))
    # Prewarm ran 3 attempts once; consuming it must NOT re-run 3 more attempts back-to-back.
    assert q_calls == 3

    # Manual retry after popping the failed prewarm runs fresh and succeeds.
    review_mode["fail"] = False
    retried = engine.next_question(NextQuestionRequest(
        snapshot=graded.snapshot,
        expected_state_version=graded.snapshot.state_version,
    ))
    assert retried.snapshot.pending_turn is not None
    assert q_calls == 4


def test_voice_coding_rejection_raises_clear_mode_guidance(setup, monkeypatch):
    provider, engine, _ = setup
    monkeypatch.setattr(
        provider,
        "review_question",
        lambda _: {"verdict": "WRONG_SKILL", "reason": "Yêu cầu mô tả bằng lời (VOICE) không thể đáp ứng tiêu chí CODING."},
    )
    task = JobTask(description="Implement AWS EC2 CLI provisioning helper",
                   evidence_spans=["Implement AWS EC2 CLI provisioning helper"], required_level=2)
    with pytest.raises(QuestionUnavailableError, match=r"Giọng nói \(VOICE\).*Văn bản \(TEXT\)"):
        start(engine, [skill("aws", job_tasks=[task])], interaction_mode="VOICE", focused_question_mode=Mode.CODING)
