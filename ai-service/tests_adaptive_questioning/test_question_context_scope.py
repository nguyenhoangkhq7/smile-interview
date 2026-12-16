"""Question generation sees its probe chain without leaking unrelated answers."""
import json

import pytest

from adaptive_questioning.evidence.dspy_modules import (
    MAX_GENERATOR_HISTORY_ANSWER_CHARS,
    build_calibrated_question_payload,
    build_judge_inputs,
    compact_prompt_criterion,
)
from adaptive_questioning.evidence.models import (
    Action,
    ChecklistRef,
    Criterion,
    JobTask,
    Question,
    RecheckTarget,
    RecordedEvidence,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import encode_context
from adaptive_questioning.evidence.question_validation import validate_question
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, answer, skill, start


class RecordingProvider(ScriptedProvider):
    def __init__(self):
        super().__init__()
        self.contexts = []

    def question(self, context):
        self.contexts.append(("question", json.loads(context)))
        return super().question(context)

    def review_question(self, context):
        self.contexts.append(("review", json.loads(context)))
        return super().review_question(context)


@pytest.fixture
def audit():
    provider = RecordingProvider()
    return provider, EvidenceWorkflow(provider, policy=InterviewPolicy(allow_extension_probes=False))


def task_skill(name: str = "java"):
    desc = f"Phân tích và tối ưu truy vấn bằng {name}"
    return skill(name, job_tasks=[JobTask(description=desc, evidence_spans=[desc], required_level=2)])


def question_context(provider):
    return next(values for kind, values in reversed(provider.contexts) if kind == "question")


@pytest.mark.parametrize("expected, keep_expected", [
    ("Returns the correct total.", False),
    ("Shows how the total was calculated.", True),
    ("Returns the correct total. ", True),
])
def test_prompts_omit_duplicate_target_evidence_without_changing_the_rubric(expected, keep_expected):
    criterion = Criterion(
        criterion_id="totals:c1",
        expected_evidence=expected,
        at_target="Returns the correct total.",
        below_target="Misses a subtotal.",
        above_target="Checks an edge case.",
        variants=[dict(
            variant_id="target",
            depth=2,
            difficulty=2,
            evidence_role="TARGET",
            task_features="Bounded calculation",
            expected_evidence="Returns the correct total.",
        )],
    )
    saved = criterion.model_dump(mode="json")
    context = {"objective": {"criteria": [saved]}, "required_question_contract": {"mode": "DEBUGGING", "depth": 2, "difficulty": 2}}

    _, question_payload = build_calibrated_question_payload(context)
    judge = json.loads(build_judge_inputs(json.dumps(context))["rubric_criterion"])
    compacted = compact_prompt_criterion(saved)

    for item in (
        question_payload["target_criterion"]["criteria"][0],
        judge["criteria"][0],
        compacted,
    ):
        assert item["at_target"] == saved["at_target"]
        assert ("expected_evidence" in item) == keep_expected
        if keep_expected:
            assert item["expected_evidence"] == expected
    assert saved["expected_evidence"] == expected
    assert criterion.model_dump(mode="json") == saved


@pytest.mark.parametrize("interaction_mode", ["TEXT", "VOICE"])
def test_switching_objective_excludes_unrelated_answer_but_preserves_transcript(audit, interaction_mode):
    provider, engine = audit
    initial = start(
        engine,
        [task_skill(name="java"), task_skill(name="python")],
        interaction_mode=interaction_mode,
        max_questions=4,
    )
    # Disable extension probes so passing objective 1 switches immediately to objective 2.
    unrelated_answer = "PRIVATE_OTHER_OBJECTIVE_ANSWER " * 500
    result = answer(engine, initial.snapshot, unrelated_answer)
    assert result.snapshot.pending_turn.objective_id != initial.snapshot.pending_turn.objective_id
    context = question_context(provider)
    assert context["history"] == []
    assert context["prior_observations"] == []
    assert context["other_questions"] == []
    assert initial.snapshot.pending_turn.question.text not in json.dumps(context)
    assert "PRIVATE_OTHER_OBJECTIVE_ANSWER" not in json.dumps(context)
    assert result.snapshot.turns[0].answer == unrelated_answer
    assert result.public.turns[0].answer == unrelated_answer
    old_context = dict(context, history=[turn.model_dump(mode="json") for turn in result.snapshot.turns])
    assert len(json.dumps(context)) < len(json.dumps(old_context)) / 2


def test_switching_criterion_keeps_decisions_outside_the_active_grading_history(audit):
    provider, engine = audit
    provider.criterion_count = 2
    initial = start(engine, [task_skill()])
    result = answer(engine, initial.snapshot, "ANSWER_FOR_PREVIOUS_CRITERION")
    assert result.snapshot.pending_turn.objective_id == initial.snapshot.pending_turn.objective_id
    assert result.snapshot.pending_turn.question.criterion_ids != initial.snapshot.pending_turn.question.criterion_ids
    context = question_context(provider)
    assert context["history"] == []
    assert context["case_notes"][0]["candidate_account"] == "ANSWER_FOR_PREVIOUS_CRITERION"
    _, payload = build_calibrated_question_payload(context)
    assert payload["session_context"]["case_notes"] == context["case_notes"]
    assert context["other_questions"] == [{
        "question": initial.snapshot.pending_turn.question.text,
        "truncated": False,
    }]


def test_repetition_guard_still_checks_questions_from_other_objectives(audit, monkeypatch):
    provider, engine = audit
    initial = start(engine, [task_skill(), task_skill(name="python")])
    previous_question = initial.snapshot.pending_turn.question.text
    original_question = provider.question
    attempts = []

    def repeat_once(context):
        values = json.loads(context)
        attempts.append(values)
        question = original_question(context)
        if len(attempts) == 1:
            question.text = previous_question
        return question

    monkeypatch.setattr(provider, "question", repeat_once)
    result = answer(engine, initial.snapshot)
    assert len(attempts) == 2
    assert attempts[0]["history"] == []
    assert attempts[0]["other_questions"] == []
    assert "repeats a prior turn" in attempts[1]["validation_error"]
    assert result.snapshot.pending_turn.question.text != previous_question
    assert len(result.snapshot.turns) == 1


def test_clarification_keeps_full_original_question_answer_and_scope(audit):
    provider, engine = audit
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    initial = start(engine, [task_skill()])
    first = answer(engine, initial.snapshot, "FIRST_UNCLEAR_ANSWER")
    assert first.snapshot.pending_turn.action == Action.CLARIFY
    context = question_context(provider)
    first_turn = first.snapshot.turns[0]
    assert context["history"][0]["turn_id"] == first_turn.turn_id
    assert context["history"][0]["answer"] == first_turn.answer
    assert "judgment" not in context["history"][0]
    assert context["required_question_contract"]["evidence_scope"] == initial.snapshot.pending_turn.question.evidence_scope
    assert context["prior_observations"][0]["response_excerpt"] == "FIRST_UNCLEAR_ANSWER"
    review = next(values for kind, values in reversed(provider.contexts) if kind == "review")
    assert review["history"] == [{"question": first_turn.question.text, "answer": first_turn.answer}]
    assert set(review["criterion"]) <= {"criterion_id", "at_target", "expected_evidence"}
    assert review["variant_contract"] == context["required_question_contract"]
    second = answer(engine, first.snapshot, "SECOND_UNCLEAR_ANSWER")
    context = question_context(provider)
    assert [turn["answer"] for turn in context["history"]] == ["FIRST_UNCLEAR_ANSWER", "SECOND_UNCLEAR_ANSWER"]
    assert context["other_questions"] == []
    assert len(second.snapshot.turns) == 2


def test_clarification_uses_the_same_graded_gap_for_generation_and_review(audit, monkeypatch):
    provider, engine = audit
    previous_judge = provider.judge
    reviewed = []

    def judge(context):
        judgment = previous_judge(context)
        observation = judgment.observations[0]
        observation.observation, observation.performance = "UNCLEAR", "UNDETERMINED"
        observation.response_excerpt = "Em giữ khách chưa có đơn."
        observation.unresolved_aspects = ["Chưa giải thích tác động của bộ lọc trạng thái."]
        return judgment

    base_review = provider.review_question

    def review(context):
        reviewed.append(json.loads(context))
        return base_review(context)

    initial = start(engine, [task_skill()])
    monkeypatch.setattr(provider, "judge", judge)
    monkeypatch.setattr(provider, "review_question", review)
    reply = "Nội dung mở đầu. " * 50 + "Em giữ khách chưa có đơn."
    result = answer(engine, initial.snapshot, reply)

    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert result.snapshot.turns[0].judgment is not None
    generated = question_context(provider)
    _, payload = build_calibrated_question_payload(generated)
    focus = payload["session_context"]["clarification_focus"]
    assert focus == reviewed[0]["clarification_focus"] == {
        "criterion_id": initial.snapshot.pending_turn.question.criterion_ids[0],
        "missing_details": ["Chưa giải thích tác động của bộ lọc trạng thái."],
        "answer_excerpt": "Em giữ khách chưa có đơn.",
    }
    assert len(reviewed) == 1 and reviewed[0]["history"][-1]["answer"] == reply
    assert result.snapshot.pending_turn.question.evidence_scope == initial.snapshot.pending_turn.question.evidence_scope


def test_resumed_chain_keeps_contradictions_and_isolates_unrelated_turns(audit):
    provider, engine = audit
    provider.criterion_count = 2
    snapshot = start(engine, [task_skill(), task_skill(name="python")]).snapshot
    state = snapshot.objectives[snapshot.queue[0]]
    target, other = [criterion.criterion_id for criterion in state.objective.criteria]
    original = snapshot.pending_turn.model_copy(deep=True)
    original.turn_id, original.answer = "main", "ORIGINAL_TARGET_ANSWER"
    original.question.criterion_ids = [target]
    unrelated = original.model_copy(deep=True)
    unrelated.turn_id, unrelated.answer = "unrelated", "UNRELATED_ANSWER"
    unrelated.objective_id = snapshot.queue[1]
    unrelated.question.criterion_ids = [target]
    unrelated.question.text = "Other question " * 100
    other_criterion = original.model_copy(deep=True)
    other_criterion.turn_id, other_criterion.answer = "other-criterion", "OTHER_CRITERION_ANSWER"
    other_criterion.question.criterion_ids = [other]
    other_criterion.question.text = "Same objective other criterion " * 30
    followup = original.model_copy(deep=True)
    followup.turn_id, followup.answer = "followup", "CONFLICTING_TARGET_ANSWER"
    followup.question.criterion_ids = [target]
    snapshot.turns = [original, unrelated, other_criterion, followup]
    state.evidence_history = [
        RecordedEvidence(
            turn_id="followup",
            criterion_id=target,
            question_depth=original.question_depth,
            question_difficulty=original.question_difficulty,
            evidence_role=original.evidence_role,
            variant_id=original.variant_id,
            response_excerpt=followup.answer,
            observation="CONTRADICTS",
            performance="BELOW",
            rationale="Conflicting evidence",
        ),
        RecordedEvidence(
            turn_id="different-criterion",
            criterion_id=other,
            question_depth=original.question_depth,
            question_difficulty=original.question_difficulty,
            evidence_role=original.evidence_role,
            variant_id=original.variant_id,
            response_excerpt="UNRELATED_EVIDENCE",
            observation="SUPPORTS",
            performance="AT_TARGET",
            rationale="Other criterion",
        ),
    ]
    before = snapshot.model_dump(mode="json")
    raw_context = engine._question_context(snapshot, Action.VERIFY)
    context = json.loads(encode_context(raw_context))
    assert [turn["turn_id"] for turn in context["history"]] == ["main", "followup"]
    assert context["prior_observations"][0]["observation"] == "CONTRADICTS"
    assert len(context["prior_observations"]) == 1
    assert context["other_questions"] == [{"question": other_criterion.question.text, "truncated": False}]
    assert "Other question" not in json.dumps(context)
    assert context["case_notes"][0]["candidate_account"] == "OTHER_CRITERION_ANSWER"
    assert "UNRELATED_ANSWER" not in json.dumps(context)
    assert "UNRELATED_EVIDENCE" not in json.dumps(context)
    review = json.loads(engine._review_context(raw_context, original.question))
    assert "history" not in review
    assert "OTHER_CRITERION_ANSWER" not in json.dumps(review)
    assert snapshot.model_dump(mode="json") == before


def test_build_question_payload_deduplicates_progress_retries_and_clips_long_answers():
    long_answer = "A" * (MAX_GENERATOR_HISTORY_ANSWER_CHARS + 500)
    raw = {
        "action": "CLARIFY",
        "objective": {"skill_id": "sql", "claim": "Tối ưu SQL", "target_depth": 3, "criteria": []},
        "required_question_contract": {"mode": "DEBUGGING", "depth": 3, "difficulty": 2, "criterion_ids": ["c1"]},
        "criterion_progress": {
            "turns_spent": 2,
            "stagnant_turns": 1,
            "observed_cases": ["3:sql-slow"],
            "stop_reason": None,
            "clarification_spent": True,
            "unresolved_aspects": ["chưa nêu chi phí write"],
        },
        "history": [{"action": "INITIAL", "question_depth": 3, "question": "Q1?", "answer": long_answer}],
        "rejected_draft": "Draft 2",
        "rejected_drafts": ["Draft 1", "Draft 2"],
    }
    _, payload = build_calibrated_question_payload(raw)
    session_ctx = payload["session_context"]

    assert session_ctx["criterion_progress"] == {
        "clarification_spent": True,
        "unresolved_aspects": ["chưa nêu chi phí write"],
    }
    assert "rejected_draft" not in session_ctx
    assert session_ctx["rejected_drafts"] == ["Draft 1", "Draft 2"]
    assert len(session_ctx["history"][0]["answer"]) == MAX_GENERATOR_HISTORY_ANSWER_CHARS + 1
    assert session_ctx["history"][0]["answer"].endswith("…")


def test_recheck_does_not_duplicate_source_questions_into_other_questions(audit):
    _, engine = audit
    started = start(engine, [task_skill()])
    state = next(iter(started.snapshot.objectives.values()))
    source_q = started.public.pending_turn.question
    recheck_req = started.snapshot.model_copy(deep=True)
    recheck_req.config.recheck = ChecklistRef(taskId=1, checklistItemId=1)
    recheck_req.recheck_target = RecheckTarget(
        objective_id=state.objective.objective_id,
        criterion_id=state.objective.criteria[0].criterion_id,
        rubric_fingerprint="fp",
        source_questions=[source_q],
        source_scopes=["prior-scope"],
    )
    recheck_req.turns = []
    ctx = engine._question_context(recheck_req, Action.INITIAL)
    assert ctx["recheck_sources"] == [source_q]
    assert ctx["other_questions"] == []
    _, payload = build_calibrated_question_payload(json.loads(encode_context(ctx)))
    session_ctx = payload["session_context"]
    assert session_ctx["source_questions"] == [source_q]
    assert session_ctx["covered_scopes"] == ["prior-scope"]
    assert "other_questions" not in session_ctx


def test_recheck_reports_distinct_scope_collision_and_near_source_errors(audit):
    _, engine = audit
    started = start(engine, [task_skill()])
    state = next(iter(started.snapshot.objectives.values()))
    source_q = started.public.pending_turn.question
    recheck_req = started.snapshot.model_copy(deep=True)
    recheck_req.config.recheck = ChecklistRef(taskId=1, checklistItemId=1)
    recheck_req.recheck_target = RecheckTarget(
        objective_id=state.objective.objective_id,
        criterion_id=state.objective.criteria[0].criterion_id,
        rubric_fingerprint="fp",
        source_questions=[source_q],
        source_scopes=["xq07-nextjs-data-fetching"],
    )
    recheck_req.turns = []
    ctx = engine._question_context(recheck_req, Action.INITIAL)
    contract = ctx["required_question_contract"]

    reused_scope_q = Question(
        text="Hãy thiết kế cơ chế cache phía server cho trang giỏ hàng Next.js mà không lộ token sang client?",
        criterion_ids=contract["criterion_ids"],
        mode=contract["mode"],
        depth=contract["depth"],
        difficulty=contract["difficulty"],
        evidence_role=contract["evidence_role"],
        variant_id=contract["variant_id"],
        evidence_scope="xq07-nextjs-data-fetching",
    )
    outcome = validate_question(reused_scope_q, ctx)
    assert any("xq07-nextjs-data-fetching" in err and "source_scopes" in err for err in outcome.hard_errors)
    assert not any("Use a new concrete scenario" in err for err in outcome.hard_errors)

    near_source_q = Question(
        text=source_q,
        criterion_ids=contract["criterion_ids"],
        mode=contract["mode"],
        depth=contract["depth"],
        difficulty=contract["difficulty"],
        evidence_role=contract["evidence_role"],
        variant_id=contract["variant_id"],
        evidence_scope="new-distinct-scope",
    )
    near_outcome = validate_question(near_source_q, ctx)
    assert "Use a new concrete scenario distinct from the earlier attempt." in near_outcome.hard_errors
