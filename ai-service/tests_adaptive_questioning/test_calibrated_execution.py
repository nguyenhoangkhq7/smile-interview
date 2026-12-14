"""Executable coding exercises retain language, strict oracle, and 0%-crash auto-downgrade."""
from collections import Counter
from types import SimpleNamespace

import pytest

from adaptive_questioning.evidence.code_runner import (
    CodeRunnerError, CodingSpec, ExecutionResult, LocalSubprocessCodeRunner,
)
from adaptive_questioning.evidence.coding_language_policy import execution_contract
from adaptive_questioning.evidence.models import Action, InterviewConfig, Mode, Question, SuitableMode
from adaptive_questioning.evidence.planning import select_mode
from adaptive_questioning.evidence.rubric_calibration import deterministic_variants
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_calibrated_blueprint import Provider, builder
from test_evidence_workflow import skill


def example(language):
    if language == "sql":
        return CodingSpec(
            language=language,
            setup_sql="CREATE TABLE t(v INTEGER);",
            starter_code="-- query",
            reference_solution="SELECT SUM(v) FROM t",
            sample_tests=[dict(input_data="INSERT INTO t VALUES (1),(2);", expected_output="[[3]]")],
            hidden_tests=[dict(input_data="INSERT INTO t VALUES (7);", expected_output="[[7]]")],
        )
    entry = "def total(xs):" if language == "python" else "function total(xs) {"
    return CodingSpec(
        language=language,
        entry_point="total",
        starter_code=entry + (" pass" if language == "python" else "}"),
        reference_solution=entry + (" return sum(xs)" if language == "python"
                                    else "return xs.reduce((a,b)=>a+b,0);}"),
        sample_tests=[dict(input_data="[1,2]", expected_output="3")],
        hidden_tests=[dict(input_data="[7]", expected_output="7")],
    )


def task(spec):
    return Question(
        text="Tính tổng.", mode=Mode.CODING, depth=2, criterion_ids=["c"],
        evidence_scope="case", coding_spec=spec, requires_code=True,
    )


def contract(language):
    return dict(
        require_coding_spec=True,
        coding_language=language,
        required_question_contract={"depth": 2, "difficulty": 2, "execution_contract": execution_contract(language)},
    )


@pytest.mark.parametrize("language", ["sql", "python", "javascript"])
def test_reference_passes_actual_local_runner_and_invalid_expected_is_never_rewritten(language):
    engine = EvidenceWorkflow(Provider(), code_runner=LocalSubprocessCodeRunner())
    spec = example(language)
    ctx = contract(language)
    assert not engine._question_coding_error(task(spec), ctx)
    spec.hidden_tests[0].expected_output = "9999"
    result = engine._question_coding_error(task(spec), ctx)
    assert "reference_solution_failed_tests:1/2" in result
    assert "9999" not in result
    assert spec.hidden_tests[0].expected_output == "9999"


@pytest.mark.parametrize("language", ["java", "cpp", "go"])
def test_compiled_language_disabled_auto_downgrades_instead_of_crashing(monkeypatch, language):
    from test_calibrated_interview import start

    monkeypatch.delenv("CODE_RUNNER_COMPILED", raising=False)
    provider = Provider()
    engine, initial = start(provider)
    snapshot = initial.snapshot
    state = snapshot.objectives[snapshot.queue[0]]
    state.selected_mode = Mode.CODING
    state.objective.suitable_modes[0].mode = Mode.CODING
    state.objective.target_depth = 2
    state.objective.criteria[0].variants = [
        v.model_dump(mode="json") for v in deterministic_variants(
            depth=2,
            difficulty=state.objective.target_difficulty,
            extension_depth=state.objective.extension_depth,
            at_target=state.objective.criteria[0].at_target,
            above_target=state.objective.criteria[0].above_target,
            task_features="Dữ kiện mục tiêu",
            allow_extension=True,
        )
    ]
    ctx = engine._question_context(snapshot, Action.INITIAL, coding_language=language)
    assert not ctx.get("require_coding_spec")
    assert ctx["required_question_contract"]["mode"] == Mode.CODING
    assert "stdin" in execution_contract(language)


def test_can_only_reroute_to_approved_alternative_without_changing_target(monkeypatch):
    monkeypatch.delenv("CODE_RUNNER_COMPILED", raising=False)
    obj, = builder("Junior").build([skill("java")]).objectives
    obj.target_depth = 2
    obj.claim = "Áp dụng Java Collections để lọc dữ liệu."
    obj.suitable_modes = [SuitableMode(mode=Mode.CODING), SuitableMode(mode=Mode.TECHNICAL_EXPLANATION)]
    before = obj.model_dump()
    assert select_mode(obj, InterviewConfig(), Counter()) == Mode.TECHNICAL_EXPLANATION
    assert obj.model_dump() == before
    assert select_mode(obj, InterviewConfig(mode="FOCUSED", focused_question_mode=Mode.CODING),
                       Counter()) == Mode.CODING
    obj.claim = "Viết hàm Java để lọc dữ liệu."
    assert select_mode(obj, InterviewConfig(), Counter()) == Mode.CODING
    obj.suitable_modes.pop()
    assert select_mode(obj, InterviewConfig(), Counter()) == Mode.CODING


def test_coding_contract_requires_language_hidden_tests_and_reference():
    engine = EvidenceWorkflow(Provider())
    assert "starter" in engine._question_coding_error(task(None), contract("python"))
    assert "language=python" in engine._question_coding_error(task(example("sql")), contract("python"))
    for field, value in [("starter_code", ""), ("sample_tests", []), ("hidden_tests", []), ("reference_solution", "")]:
        draft = example("sql").model_copy(update={field: value})
        assert engine._question_coding_error(task(draft), contract("sql"))


def test_only_failed_spec_can_retry_the_same_unasked_stem():
    from test_calibrated_interview import start

    provider = Provider()
    engine, initial = start(provider)
    engine.code_runner = LocalSubprocessCodeRunner()
    snapshot = initial.snapshot
    ctx = engine._question_context(snapshot, Action.INITIAL)
    ctx.update(coding_language="sql", require_coding_spec=True)
    c = ctx["required_question_contract"]
    c.update(mode=Mode.CODING, depth=2, execution_contract=execution_contract("sql"))
    generate = provider.question
    broken, valid = example("sql"), example("sql")
    broken.reference_solution = "SELECT 0"
    specs = iter([broken, valid, valid, valid])
    stem = "Liên hệ JD Java. Với bảng t(v), hãy viết truy vấn SQL tính tổng v?"
    provider.question = lambda raw: generate(raw).model_copy(update={
        "text": stem, "requires_code": True, "coding_spec": next(specs)})
    result = engine._generate_valid_question(ctx, snapshot)
    assert result.coding_spec == valid
    normalized = engine._normalize_question_text(result.text)
    for previous, rejected in [({normalized}, set()), (set(), {normalized})]:
        _, errors, _, repeated = engine._question_attempt(ctx, previous, rejected)
        assert repeated and errors


def test_strict_oracle_executes_once_and_does_not_swallow_infrastructure_errors():
    calls = []

    def execute(**kwargs):
        calls.append(kwargs)
        if len(calls) > 1:
            raise CodeRunnerError()
        return ExecutionResult(language="sql", passed=2, total=2)

    engine = EvidenceWorkflow(Provider(), code_runner=SimpleNamespace(execute=execute))
    ctx = contract("sql") | {"require_coding_spec": False}
    question = task(example("sql"))
    assert not engine._question_coding_error(question, ctx)
    assert engine._finalize_coding_spec(question, ctx) is question
    assert len(calls) == 1 and len(calls[0]["cases"]) == 2
    with pytest.raises(CodeRunnerError):
        engine._question_coding_error(question, ctx)


@pytest.mark.parametrize("replacement,accepted", [
    ("SELECT SUM(v) FROM t", True),
    ("SELECT 999 FROM t", False),
    ("", False),
    ("x" * 8001, False),
])
def test_private_repair_uses_original_tests_and_is_bounded(replacement, accepted):
    provider = Provider()
    calls = []

    def repair(copy, convention):
        calls.append(convention)
        copy.text = "This change must not escape."
        copy.coding_spec.hidden_tests[0].expected_output = "[[999]]"
        copy.coding_spec.sample_tests.clear()
        return replacement

    provider.repair_reference = repair
    engine = EvidenceWorkflow(provider, code_runner=LocalSubprocessCodeRunner())
    ctx = contract("sql")
    draft = task(example("sql"))
    draft.coding_spec.reference_solution = "SELECT 0"
    original = draft.model_dump()
    error = engine._question_coding_error(draft, ctx)
    assert "reference_solution_failed_tests" in error
    revised, failure = engine._repair_reference(draft, ctx, error)
    assert bool(failure) != accepted and draft.model_dump() == original
    assert revised.text == draft.text and revised.coding_spec.to_public() == draft.coding_spec.to_public()
    assert revised.coding_spec.hidden_tests == draft.coding_spec.hidden_tests
    assert revised.coding_spec.reference_solution == (replacement if accepted else "SELECT 0")
    assert engine._repair_reference(draft, ctx, error) == (draft, error)
    assert calls == [execution_contract("sql")]


def test_reference_repair_does_not_apply_to_legacy_or_clarifications():
    provider = Provider()
    provider.repair_reference = lambda *args: pytest.fail("must preserve this exercise")
    engine = EvidenceWorkflow(provider)
    draft = task(example("sql"))
    for contract_data in ({"depth": 2}, {"depth": 2, "difficulty": 3, "evidence_scope": "case"}):
        result, error = engine._repair_reference(draft, {"required_question_contract": contract_data}, "invalid")
        assert result is draft and error == "invalid"
