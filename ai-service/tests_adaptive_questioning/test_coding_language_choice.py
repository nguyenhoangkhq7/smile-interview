"""Verify algorithm coding language selection, locking, retries, and compiler gates."""
import json

import pytest

from adaptive_questioning.evidence.code_runner import CodingSpec, CodingTestCase, ExecutionResult
from adaptive_questioning.evidence.models import NextQuestionRequest, RunCodeRequest
from skill_gap.domain.models import JobTask
from test_evidence_workflow import setup, skill, skill_with_task, start

LANGUAGES = ["python", "javascript", "sql", "java", "cpp", "go"]
STARTERS = {
    "python": "def solve(values):\n    pass",
    "javascript": "function solve(values) {}",
    "sql": "SELECT value FROM inputs;",
    "java": "public class Main { public static void main(String[] args) {} }",
    "cpp": "int main() {}",
    "go": "package main\nfunc main() {}",
}


def coding_spec(language):
    return CodingSpec(
        language=language,
        starter_code=STARTERS[language],
        entry_point="solve" if language in ("python", "javascript") else "",
        setup_sql="CREATE TABLE inputs(value INTEGER);" if language == "sql" else "",
        sample_tests=[CodingTestCase(name="sample", expected_output="2")],
        hidden_tests=[CodingTestCase(name="hidden", expected_output="3")],
        reference_solution=STARTERS[language],
    )


class RecordingRunner:
    def __init__(self):
        self.calls = []

    def execute(self, **request):
        self.calls.append(request)
        total = len(request["cases"])
        return ExecutionResult(language=request["language"], passed=total, total=total)


@pytest.mark.parametrize("language", LANGUAGES)
def test_algorithm_waits_before_generation_and_uses_selected_language(setup, monkeypatch, language):
    provider, engine, _ = setup
    calls = []
    original = provider.question
    monkeypatch.setenv("CODE_RUNNER_COMPILED", "true")
    runner = RecordingRunner()
    engine.code_runner = runner

    def generate(context):
        calls.append(json.loads(context))
        question = original(context)
        question.coding_spec = coding_spec(language)
        return question

    monkeypatch.setattr(provider, "question", generate)
    session = start(engine, [skill_with_task("data_structures_and_algorithms", "Implement a sorting algorithm")],
                    focused_question_mode="CODING")
    assert not calls and not runner.calls
    assert session.public.awaiting_question and session.public.pending_turn is None
    assert set(session.public.coding_language_options) == set(LANGUAGES)
    payload = {"snapshot": session.snapshot, "expected_state_version": session.snapshot.state_version}
    undispatched = engine.next_question(NextQuestionRequest(**payload))
    assert undispatched.public.awaiting_question and undispatched.public.pending_turn is None
    assert set(undispatched.public.coding_language_options) == set(LANGUAGES)
    assert not calls

    delivered = engine.next_question(NextQuestionRequest(**payload, coding_language=language))
    assert calls[0]["required_question_contract"]["coding_language"] == language
    assert len(runner.calls) == 1 and runner.calls[0]["language"] == language
    assert [case.name for case in runner.calls[0]["cases"]] == ["sample", "hidden"]
    assert not delivered.public.coding_language_options and not delivered.public.awaiting_question
    assert delivered.public.pending_turn.coding_spec.starter_code == STARTERS[language]
    assert delivered.public.pending_turn.coding_language == language
    assert "hidden_tests" not in delivered.public.pending_turn.coding_spec.model_dump()


def test_language_task_locks_selection_and_rejects_wrong_preview_language(setup, monkeypatch):
    provider, engine, _ = setup
    task = JobTask(description="Implement the sorting algorithm in Java",
                   evidence_spans=["Implement the sorting algorithm in Java"], required_level=2)
    original = provider.question
    seen = []

    def generate(context):
        seen.append(json.loads(context))
        return original(context)

    monkeypatch.setattr(provider, "question", generate)
    session = start(engine, [skill("algorithms", job_tasks=[task])], focused_question_mode="CODING")
    assert not session.public.coding_language_options
    assert session.public.pending_turn.coding_language == "java"
    assert seen[0]["required_question_contract"]["coding_language"] == "java"
    with pytest.raises(ValueError, match="ngôn ngữ đã chỉ định"):
        engine.run_code(RunCodeRequest(snapshot=session.snapshot, turn_id=session.public.pending_turn.turn_id,
                                       code="print(1)", language="python"))


def test_algorithm_retries_when_draft_uses_a_different_language(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    attempted = []
    engine.code_runner = RecordingRunner()

    def generate(context):
        attempted.append(json.loads(context))
        question = original(context)
        question.coding_spec = coding_spec("javascript" if len(attempted) == 1 else "python")
        return question

    monkeypatch.setattr(provider, "question", generate)
    session = start(engine, [skill_with_task("dsa", "Implement a sorting algorithm")], focused_question_mode="CODING")
    delivered = engine.next_question(NextQuestionRequest(
        snapshot=session.snapshot, expected_state_version=session.snapshot.state_version, coding_language="python",
    ))
    assert len(attempted) == 2
    assert "Use coding_spec.language=python" in attempted[1]["validation_error"]
    assert delivered.public.pending_turn.coding_spec.language == "python"


def test_algorithm_does_not_offer_disabled_compilers(setup, monkeypatch):
    _, engine, _ = setup
    monkeypatch.delenv("CODE_RUNNER_COMPILED", raising=False)
    session = start(engine, [skill_with_task("algorithm_design", "Implement a sorting algorithm")])
    assert session.public.coding_language_options == ["python", "javascript", "sql"]
    with pytest.raises(ValueError, match="ngôn ngữ được hỗ trợ"):
        engine.next_question(NextQuestionRequest(
            snapshot=session.snapshot, expected_state_version=session.snapshot.state_version, coding_language="go",
        ))
