"""Verify hard vs soft question validation, Pure Calibrated V1 best-of-2 selection, and prewarm."""
import json

import dspy
import pytest

from adaptive_questioning.evidence.dspy_modules import build_calibrated_question_payload
from adaptive_questioning.evidence.models import (
    Action,
    Mode,
    NextQuestionRequest,
    Question,
    TransitionRequest,
)
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, _judge_reasoning_effort
from adaptive_questioning.evidence.question_validation import (
    VOICE_MAX_WORDS,
    VOICE_SOFT_MAX_WORDS,
    single_question,
    validate_question,
)
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import answer, setup, start


def test_validate_question_splits_hard_and_soft_errors():
    contract = {
        "mode": Mode.DEBUGGING,
        "depth": 2,
        "difficulty": 2,
        "evidence_role": "TARGET",
        "variant_id": "target",
        "criterion_ids": ["c1"],
    }
    soft_voice = Question(
        text=" ".join(["API"] * VOICE_MAX_WORDS + ["chậm?"]),
        evidence_scope="slow-api",
        **contract,
    )
    outcome = validate_question(soft_voice, {"required_question_contract": contract, "interaction_mode": "VOICE"})
    assert outcome.hard_errors == []
    assert len(outcome.soft_errors) == 1

    hard_voice = Question(
        text=" ".join(["API"] * VOICE_SOFT_MAX_WORDS + ["chậm?"]),
        evidence_scope="slow-api",
        **contract,
    )
    hard_outcome = validate_question(hard_voice, {"required_question_contract": contract, "interaction_mode": "VOICE"})
    assert len(hard_outcome.hard_errors) == 1
    assert hard_outcome.soft_errors == []


def test_only_extension_generation_receives_the_higher_anchor():
    objective = {
        "target_depth": 3,
        "extension_depth": 4,
        "criteria": [{"criterion_id": "x:c1", "at_target": "mốc L3", "above_target": "đánh đổi L4"}],
    }
    for action in (Action.FOLLOW_UP, Action.VERIFY, Action.DEEPER, Action.INCREASE):
        _, payload = build_calibrated_question_payload({
            "action": action.value,
            "objective": objective,
            "required_question_contract": {"mode": Mode.DEBUGGING, "depth": 3, "difficulty": 2},
        })
        target = payload["target_criterion"]
        assert ("above_target" in target["criteria"][0]) == (action in {Action.DEEPER, Action.INCREASE})


def test_result_and_query_change_are_separate_tasks():
    assert not single_question("Hai nhóm NULL cho kết quả gì và bạn có đổi truy vấn không?")
    assert single_question("Hai nhóm NULL cho kết quả gì và vì sao?")


@pytest.mark.parametrize("text", [
    "So sánh kết quả khi dùng `WHERE` và `HAVING` cho tổng của từng nhóm.",
    "Bạn chọn (A) lọc từng đơn, hay (B) lọc trên tổng của cả nhóm?",
])
def test_easier_probe_cannot_supply_the_method_or_labeled_answers(text):
    contract = {
        "mode": Mode.TECHNICAL_EXPLANATION,
        "depth": 1,
        "difficulty": 2,
        "evidence_role": "DIAGNOSTIC",
        "variant_id": "easier_l1",
        "criterion_ids": ["c1"],
    }
    question = Question(text=text, evidence_scope="sales", **contract)
    context = {
        "action": Action.EASIER,
        "required_question_contract": contract,
        "answer_terms_to_withhold": ["having"],
    }
    assert validate_question(question, context).hard_errors


@pytest.mark.parametrize("verdict", ["GIVES_SOLUTION", "UNANSWERABLE", "WRONG_SKILL", "MULTIPLE_TASKS", "RUBRIC_MISMATCH", "INSUFFICIENT_EVIDENCE"])
def test_hard_alignment_verdicts_never_leak_and_fall_back_to_deterministic_reserve(setup, monkeypatch, verdict):
    provider, engine, _ = setup
    first = start(engine)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    base_review = provider.review_question
    monkeypatch.setattr(
        provider,
        "review_question",
        lambda ctx: base_review(ctx).model_copy(update={"verdict": verdict, "reason": "Lỗi nghiêm trọng"}),
    )
    res = answer(engine, first.snapshot)
    assert res.snapshot.pending_turn is not None
    assert res.snapshot.pending_turn.local_reserve is True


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
    base_review = provider.review_question
    monkeypatch.setattr(provider, "question", slightly_long_voice)
    monkeypatch.setattr(
        provider,
        "review_question",
        lambda ctx: (reviews.append(ctx), base_review(ctx))[1],
    )
    result = start(engine, interaction_mode="VOICE")

    assert result.snapshot.pending_turn is not None
    assert draft_count == 2
    assert len(reviews) == 1
    assert not result.snapshot.pending_turn.local_reserve

    # If the unreviewed soft candidate violates a hard alignment verdict, it falls back safely instead of leaking.
    monkeypatch.setattr(
        provider,
        "review_question",
        lambda ctx: base_review(ctx).model_copy(update={"verdict": "GIVES_SOLUTION", "reason": "Lộ đáp án"}),
    )
    safe = start(engine, interaction_mode="VOICE")
    assert safe.snapshot.pending_turn is not None
    assert safe.snapshot.pending_turn.local_reserve is True


def test_judge_reasoning_effort_env_configuration(monkeypatch):
    monkeypatch.delenv("OPENROUTER_JUDGE_REASONING_EFFORT", raising=False)
    assert _judge_reasoning_effort() == "none"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "low")
    assert _judge_reasoning_effort() == "low"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "invalid-tier")
    assert _judge_reasoning_effort() == "none"

    monkeypatch.setenv("OPENROUTER_JUDGE_REASONING_EFFORT", "low")
    lm = dspy.LM("openai/gpt-4o-mini", api_key="test-key")
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    assert provider.judge_lm.kwargs["extra_body"] == {"reasoning": {"effort": "low"}}


def test_compiled_modules_load_all_five_calibrated_v1_modules():
    from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR, load_all_compiled_modules

    bp_mod, bp_rev, q_mod, rev_mod, j_mod = load_all_compiled_modules(DEFAULT_COMPILED_DIR)
    assert len(bp_mod.demos) >= 1
    assert len(bp_rev.demos) >= 1
    assert len(q_mod.demos) >= 2
    assert len(rev_mod.demos) >= 2
    assert len(j_mod.demos) >= 2


def test_deferred_respond_prewarms_next_question_without_duplicate_generation(setup, monkeypatch):
    provider, _, _ = setup
    engine = EvidenceWorkflow(provider, prewarm_next=True)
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
    engine.close()
