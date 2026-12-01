import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from adaptive_questioning.evidence.code_runner import CodeRunnerError, CodingSpec, CodingTestCase, ExecutionResult, HttpCodeRunner
from adaptive_questioning.evidence.coding_verification import sanitize_coding_spec
from adaptive_questioning.evidence.models import Mode, NextQuestionRequest, Question, RunCodeRequest
from adaptive_questioning.evidence import reference_verification_cache as reference_cache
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


def reference_question():
    return Question(text="Write an implementation.", criterion_ids=["c1"], mode=Mode.CODING,
                    depth=2, evidence_scope="verification", coding_spec=coding_spec("python"))


def test_identical_reference_requests_share_a_single_run_and_expire(monkeypatch):
    started, joined, release = Event(), Event(), Event()
    posts = []
    now = [0.0]
    cache = reference_cache.ReferenceVerificationCache(clock=lambda: now[0])
    runner = HttpCodeRunner("http://runner")
    question = reference_question()

    def execute(method, path, *, json, **kwargs):
        posts.append(json)
        started.set()
        assert release.wait(5), "test did not release the reference execution"
        return {"language": "python", "passed": 2, "total": 2}

    def event(name, **fields):
        if name == "coding.reference.joined":
            joined.set()

    monkeypatch.setattr(runner, "_request", execute)
    monkeypatch.setattr(reference_cache, "event", event)

    def verify():
        return sanitize_coding_spec(question, runner=runner, strict_reference=True, reference_cache=cache)

    with ThreadPoolExecutor(max_workers=2) as threads:
        first = threads.submit(verify)
        assert started.wait(5)
        second = threads.submit(verify)
        try:
            assert joined.wait(5)
        finally:
            release.set()
        assert first.result(timeout=5).coding_spec and second.result(timeout=5).coding_spec
    assert verify().coding_spec and len(posts) == 1
    assert posts[0]["purpose"] == "reference"
    assert [case["name"] for case in posts[0]["cases"]] == ["sample", "hidden"]
    now[0] += reference_cache.CACHE_TTL_SECONDS
    assert verify().coding_spec and len(posts) == 2


def test_changed_hidden_case_and_runner_failures_require_fresh_verification(monkeypatch):
    outcomes = iter([
        {"language": "python", "passed": 2, "total": 2},
        CodeRunnerError(),
        {"language": "python", "passed": 1, "total": 1},
        {"language": "python", "passed": 2, "total": 2},
    ])
    runner = HttpCodeRunner("http://runner")
    cache = reference_cache.ReferenceVerificationCache()
    question = reference_question()

    def execute(*args, **kwargs):
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(runner, "_request", execute)

    def verify(draft):
        return sanitize_coding_spec(draft, runner=runner, strict_reference=True, reference_cache=cache)

    assert verify(question).coding_spec
    changed = question.model_copy(deep=True)
    changed.coding_spec.hidden_tests[0].expected_output = "4"
    with pytest.raises(CodeRunnerError):
        verify(changed)
    assert verify(changed).coding_spec is None
    assert verify(changed).coding_spec
    assert verify(changed).coding_spec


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
    delivered = engine.next_question(NextQuestionRequest(snapshot=session.snapshot,
        expected_state_version=session.snapshot.state_version, coding_language="python"))
    assert len(attempted) == 2
    assert "Use coding_spec.language=python" in attempted[1]["validation_error"]
    assert delivered.public.pending_turn.coding_spec.language == "python"


def test_algorithm_does_not_offer_disabled_compilers(setup, monkeypatch):
    _, engine, _ = setup
    monkeypatch.delenv("CODE_RUNNER_COMPILED", raising=False)
    session = start(engine, [skill_with_task("algorithm_design", "Implement a sorting algorithm")])
    assert session.public.coding_language_options == ["python", "javascript", "sql"]
    with pytest.raises(ValueError, match="ngôn ngữ được hỗ trợ"):
        engine.next_question(NextQuestionRequest(snapshot=session.snapshot,
            expected_state_version=session.snapshot.state_version, coding_language="go"))
