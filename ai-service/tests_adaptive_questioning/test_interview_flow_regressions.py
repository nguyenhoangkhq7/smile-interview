import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace as Record

import pytest

from adaptive_questioning.evidence.code_runner import ExecutionResult
from adaptive_questioning.evidence.coding_verification import coding_spec_error
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.question_reserve import _sql, deterministic_fallback_question
from adaptive_questioning.evidence.question_validation import validate_question
from adaptive_questioning.evidence.workflow import EvidenceWorkflow


class FixtureRunner:
    """Only execute the fixed SQL literals below in an in-memory database."""

    def execute(self, *, code, setup_sql, cases, **kwargs):
        passed = 0
        for case in cases:
            with closing(sqlite3.connect(":memory:")) as db:
                db.executescript(setup_sql + case.input_data)
                try:
                    actual = [list(row) for row in db.execute(code)]
                except sqlite3.Error:
                    return ExecutionResult(language="sql", compile_error="Invalid query")
                passed += actual == json.loads(case.expected_output)
        return ExecutionResult(language="sql", passed=passed, total=len(cases))


def test_report_tests_must_distinguish_join_omission_and_reversed_ties():
    _, spec = _sql(False)
    spec.reference_solution = (
        "SELECT p.order_id, SUM(p.amount) AS total FROM payments p "
        "JOIN orders o ON o.id = p.order_id GROUP BY p.order_id ORDER BY total DESC, p.order_id ASC;"
    )
    runner = FixtureRunner()
    assert not coding_spec_error(spec, runner=runner)
    hidden = spec.hidden_tests[0]
    hidden.input_data = hidden.input_data.replace(",(99,50)", "")
    assert coding_spec_error(spec, runner=runner) == "sql_tests_miss_join"
    hidden.input_data = "INSERT INTO orders VALUES(2); INSERT INTO payments VALUES(2,3),(99,50);"
    hidden.expected_output = "[[2,3]]"
    assert coding_spec_error(spec, runner=runner) == "sql_tests_miss_tie_order"


@pytest.mark.parametrize("advanced", [True, False])
def test_sql_reserves_pass_oracle_but_reject_wrong_queries(advanced):
    _, spec = _sql(advanced)
    runner = FixtureRunner()
    assert not coding_spec_error(spec, runner=runner)
    for code in (
        "SELECT order_id, SUM(amount) FROM payments GROUP BY order_id ORDER BY 2 DESC, 1 ASC",
        spec.reference_solution.replace("id ASC", "id DESC"),
    ):
        result = runner.execute(code=code, setup_sql=spec.setup_sql, cases=spec.hidden_tests)
        assert not result.compile_error and result.passed < result.total


@pytest.mark.parametrize(("skill", "mode", "depth", "claim", "terms"), [
    ("Spring Boot", "DESIGN", 2, "Develop and maintain Java and Spring Boot REST APIs for an inventory platform.",
     ["API REST", "Spring Boot"]),
    ("Java", "TECHNICAL_EXPLANATION", 2, "Write technical documentation and automated tests.",
     ["Tài liệu", "kiểm thử", "API"]),
    ("SQL", "CODING", 3, "Write queries with JOIN and aggregation.", ["customers", "orders", "SQL"]),
])
def test_reserve_keeps_the_task_after_history_removes_jd_framing(skill, mode, depth, claim, terms, monkeypatch):
    context = {
        "required_question_contract": dict(mode=mode, depth=depth, difficulty=2,
                                          criterion_ids=["c"], evidence_role="TARGET", variant_id="target"),
        "objective": {"skill_id": skill.lower(), "claim": claim, "criteria": [{"criterion_id": "c"}]},
        "history": [{"question": "previous"}],
    }
    seen = set()
    for _ in range(2):
        question = deterministic_fallback_question(context, prior_seen=seen, skill_name=skill)
        assert question._local_reserve and question._observed_difficulty is None
        assert not validate_question(question, context).hard_errors
        assert all(term in question.text for term in terms)
        assert question.text.casefold() not in seen
        seen.add(question.text.casefold())

    engine = EvidenceWorkflow(Record())
    snapshot = Record(skills=[], session_id="qa")
    monkeypatch.setattr(engine, "_remaining", lambda _: 30)
    attempts = []

    def review(_, candidate):
        attempts.append(candidate.text)
        verdict = "WRONG_DEPTH" if len(attempts) == 1 else "ALIGNED"
        return verdict, "", Record(required_checks=["check"], observed_difficulty=2)

    monkeypatch.setattr(engine, "_review_calibrated_question", review)
    first = deterministic_fallback_question(context, skill_name=skill)
    approved = engine._review_reserve(context, snapshot, first, set())
    assert len(set(attempts)) == 2
    assert approved.text == attempts[1] and approved._observed_difficulty == 2
    assert not approved._local_reserve and first._local_reserve


@pytest.mark.parametrize("recover", [True, False])
def test_grounding_retries_duplicate_ids_once_without_inventing_checks(recover):
    data = {
        "turn": {"answer": "Tôi dùng LEFT JOIN để giữ đơn chưa thanh toán.", "question": {"text": "Cách nối?"}},
        "assessment_requirements": [{"requirement_id": i, "check": str(i)} for i in (1, 2)],
    }
    seen = []

    def verify(name, module, payload, **kwargs):
        seen.append(json.loads(payload))
        ids = [2, 1] if recover and len(seen) == 2 else [1, 1]
        return Record(checks=[Record(requirement_id=i, status="PRESENT", passage=1) for i in ids],
                      rationale="Đã nêu cách nối và lý do.")

    provider = Record(_structured=verify, answer_check_verifier=None, judge_deep_lm=None)
    judgment = Record(explicit_inability=False, observations=[Record(observation="UNCLEAR", performance="UNDETERMINED")],
                      requirement_checks=[Record(requirement_id=1)] * 2)
    assert DSPyAssessmentProvider._needs_grounding_fallback(data, judgment)
    if recover:
        DSPyAssessmentProvider._verify_answer_checks(provider, data, judgment)
        assert [c.requirement_id for c in judgment.requirement_checks] == [1, 2]
    else:
        with pytest.raises(ValueError, match="each requested check once"):
            DSPyAssessmentProvider._verify_answer_checks(provider, data, judgment)
    assert len(seen) == 2 and seen[1]["required_ids"] == [1, 2] and seen[1]["correction"]
