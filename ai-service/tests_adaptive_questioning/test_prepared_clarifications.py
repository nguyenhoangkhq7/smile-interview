"""CLARIFY drafts reuse the grading call and still require independent approval."""
import json

import dspy
import pytest

from adaptive_questioning.evidence.models import (
    Action, Mode, NextQuestionRequest, PreparedClarification, Snapshot, SuitableMode, TransitionRequest,
)
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_depth_policy import AuditProvider, task_skill
from test_evidence_workflow import start


DRAFT = "Trong dự án vừa kể, em đã trực tiếp quyết định việc gì?"
ANSWER = "Nhóm em cùng hoàn tất dự án."


@pytest.mark.parametrize("interaction_mode", ["TEXT", "VOICE"])
@pytest.mark.parametrize("verdict", ["ALIGNED", "TOO_VAGUE"])
def test_clarification_draft_requires_grading_and_independent_approval(monkeypatch, interaction_mode, verdict):
    provider = AuditProvider()
    provider.modes = [SuitableMode(mode=Mode.BEHAVIORAL)]
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    reviews = []
    original_judge = provider.judge

    def judge(context):
        data = json.loads(context)
        assert data["draft_clarification"]
        assert data["turn"]["answer"] == ANSWER
        result = original_judge(context)
        result.clarification_draft = DRAFT
        return result

    def review(context):
        data = json.loads(context)
        reviews.append(data)
        return verdict if data["question"] == DRAFT else "ALIGNED"

    monkeypatch.setattr(provider, "judge", judge)
    monkeypatch.setattr(provider, "review_question", review)
    engine = EvidenceWorkflow(provider)
    first = start(engine, [task_skill("Describe a team collaboration experience")],
                  max_questions=3, interaction_mode=interaction_mode).snapshot
    assert [stage for stage, _ in provider.contexts] == ["question"]
    graded = engine.respond(TransitionRequest(
        snapshot=first, turn_id=first.pending_turn.turn_id, expected_state_version=first.state_version,
        candidate_response=ANSWER, defer_question=True,
    ))
    assert [stage for stage, _ in provider.contexts] == ["question", "judge"]
    assert len(reviews) == 1
    assert DRAFT not in graded.public.model_dump_json()
    resumed = Snapshot.model_validate_json(graded.snapshot.model_dump_json())

    second = EvidenceWorkflow(provider).next_question(NextQuestionRequest(
        snapshot=resumed, expected_state_version=resumed.state_version,
    ))
    follow_up = second.snapshot.pending_turn
    assert follow_up.action == Action.CLARIFY
    assert follow_up.question.criterion_ids == first.pending_turn.question.criterion_ids
    assert follow_up.question.evidence_scope == first.pending_turn.question.evidence_scope
    assert reviews[1]["question"] == DRAFT
    assert reviews[1]["history"][-1]["answer"] == ANSWER
    assert reviews[1]["clarification_focus"]["criterion_id"] == follow_up.question.criterion_ids[0]
    if verdict == "ALIGNED":
        assert follow_up.question.text == DRAFT
        assert provider.question_number == 1
        assert len(reviews) == 2
    else:
        assert follow_up.question.text != DRAFT
        assert provider.question_number == 2
        assert len(reviews) == 3


def test_model_drafts_clarification_in_the_existing_grading_call():
    lm = dspy.utils.DummyLM([{"reasoning": "Chưa rõ vai trò của ứng viên.", "clarification_draft": DRAFT, "assessment": {
        "observations": [{"criterion_id": "c1", "observation": "NO_EVIDENCE", "performance": "UNDETERMINED",
                          "rationale": "Chưa nêu quyết định cá nhân.", "unresolved_aspects": []}],
    }}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    result = provider.judge(json.dumps({
        "turn": {"answer": ANSWER, "question": {"text": "Hãy kể về một lần làm việc nhóm."}},
        "draft_clarification": True,
    }))
    assert result.clarification_draft == DRAFT
    assert result.observations[0].observation == "NO_EVIDENCE"
    assert len(lm.history) == 1


def test_judge_returns_one_evidence_id_alongside_the_clarification():
    lm = dspy.utils.DummyLM([{"reasoning": "Còn thiếu một phần.", "clarification_draft": f"2|{DRAFT}", "assessment": {
        "observations": [{"criterion_id": "c1", "observation": "NO_EVIDENCE", "performance": "UNDETERMINED",
                          "rationale": "Chưa nêu quyết định cá nhân.", "unresolved_aspects": []}],
    }}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    result = provider.judge(json.dumps({
        "turn": {"answer": ANSWER, "question": {"text": "Hãy kể về một lần làm việc nhóm."}},
        "draft_clarification": True,
    }))
    assert result.missing_evidence_id == 2
    assert result.clarification_draft == DRAFT
    assert len(lm.history) == 1


def test_saved_clarification_must_pass_review_before_delivery(monkeypatch):
    provider = AuditProvider()
    provider.modes = [SuitableMode(mode=Mode.DESIGN)]
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    engine = EvidenceWorkflow(provider)
    first = start(engine, [task_skill("Design a service to handle outages")]).snapshot
    graded = engine.respond(TransitionRequest(
        snapshot=first, turn_id=first.pending_turn.turn_id, expected_state_version=first.state_version,
        candidate_response=ANSWER, defer_question=True,
    )).snapshot
    graded.turns[-1].prepared_clarification = PreparedClarification(
        question=DRAFT, evidence="Cần mô tả cơ chế xử lý sự cố.", evidence_id=1,
    )
    reviews = []

    def review(context):
        reviews.append(json.loads(context)["question"])
        return "WRONG_DEPTH" if reviews[-1] == DRAFT else "ALIGNED"

    monkeypatch.setattr(provider, "review_question", review)
    result = engine.next_question(NextQuestionRequest(snapshot=graded, expected_state_version=graded.state_version))
    assert result.snapshot.pending_turn.question.text != DRAFT
    assert reviews == [DRAFT, result.snapshot.pending_turn.question.text]


@pytest.mark.parametrize("leaked_term", ["circuit breaker", "retry"])
def test_clarification_draft_that_names_the_missing_solution_is_discarded(monkeypatch, leaked_term):
    provider = AuditProvider()
    provider.modes = [SuitableMode(mode=Mode.DESIGN)]
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    engine = EvidenceWorkflow(provider)
    first = start(engine, [task_skill("Design for a service outage")]).snapshot
    turn = first.pending_turn
    turn.question.text = "Nếu dịch vụ con sập, em dùng cơ chế nào để tránh sự cố lan rộng?"
    first.objectives[turn.objective_id].objective.criteria[0].expected_evidence = (
        "Dùng Circuit Breaker hoặc Retry with Backoff."
    )
    draft = f"Em sẽ cấu hình {leaked_term} thế nào để xử lý lỗi này?"
    original_judge = provider.judge
    reviewed = []

    def judge(context):
        assert leaked_term in json.loads(context)["answer_terms_to_withhold"]
        result = original_judge(context)
        result.clarification_draft = draft
        return result

    def review(context):
        reviewed.append(json.loads(context)["question"])
        return "ALIGNED"

    monkeypatch.setattr(provider, "judge", judge)
    monkeypatch.setattr(provider, "review_question", review)
    follow_up = engine.respond(TransitionRequest(
        snapshot=first, turn_id=turn.turn_id, expected_state_version=first.state_version,
        candidate_response="Cần tránh truyền sự cố sang các dịch vụ khác.",
    )).snapshot.pending_turn
    assert follow_up.action == Action.CLARIFY
    assert provider.question_number == 2
    assert reviewed == [follow_up.question.text]
    assert follow_up.question.text != draft
