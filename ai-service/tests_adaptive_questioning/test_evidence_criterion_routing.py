"""Adaptive criterion coverage and bounded probes through the real workflow."""
import json

import pytest

from adaptive_questioning.evidence.models import Action, Assessment, Snapshot
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.reporting import report
from test_evidence_workflow import setup, start, answer, skill


def state_of(result):
    return next(iter(result.snapshot.objectives.values()))


def partial(provider, monkeypatch):
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.judge
    gaps = ["initial ambiguity"]

    def judge(context):
        judgment = original(context)
        for observation in judgment.observations:
            observation.unresolved_aspects = gaps.copy() if provider.performance == "UNDETERMINED" else []
        return judgment

    monkeypatch.setattr(provider, "judge", judge)
    return gaps


def test_one_criterion_per_turn_until_all_three_are_verified(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 3
    contexts = []
    original = provider.question

    def question(context):
        contexts.append(json.loads(context))
        return original(context)

    monkeypatch.setattr(provider, "question", question)
    result = start(engine)
    asked = []
    while not result.public.is_finished:
        asked.extend(result.snapshot.pending_turn.question.criterion_ids)
        result = answer(engine, result.snapshot)
    assert len(asked) == len(set(asked)) == 3
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert all(len(c["required_question_contract"]["criterion_ids"]) == len(c["objective"]["criteria"]) == 1
               for c in contexts)
    assert all(c["probe_reason"] for c in contexts)


def test_a_single_criterion_can_take_four_turns_with_narrowing_gaps(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    gaps = partial(provider, monkeypatch)
    result = start(engine)
    criterion = result.snapshot.pending_turn.question.criterion_ids
    for gap in ["validation scope is unspecified", "input constraints are unspecified", "remaining boundary is unspecified"]:
        gaps[:] = [gap]
        result = answer(engine, result.snapshot)
        assert not result.public.is_finished
        assert result.snapshot.pending_turn.question.criterion_ids == criterion
        assert result.snapshot.pending_turn.question_depth == 2
    assert state_of(result).criterion_progress[criterion[0]].turns_spent == 3
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert state_of(result).criterion_progress[criterion[0]].turns_spent == 4


def test_clarifications_and_diagnostics_are_available_for_each_criterion(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    result = start(engine)
    for index in range(2):
        provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
        result = answer(engine, result.snapshot)
        assert result.snapshot.pending_turn.action == Action.CLARIFY
        provider.observation, provider.performance = "CONTRADICTS", "BELOW"
        result = answer(engine, result.snapshot)
        assert result.snapshot.pending_turn.action == Action.EASIER
        provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
        result = answer(engine, result.snapshot)
        assert result.snapshot.pending_turn.action == Action.FOLLOW_UP
        result = answer(engine, result.snapshot)
        assert result.public.is_finished == (index == 1)
    progress = list(state_of(result).criterion_progress.values())
    assert all(p.clarification_spent and p.easier_spent and p.turns_spent == 4 for p in progress)
    assert state_of(result).assessment == Assessment.AT


def test_stagnation_switches_criteria_and_does_not_fail_candidate(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    result = start(engine)
    first = result.snapshot.pending_turn.question.criterion_ids
    for _ in range(3):
        result = answer(engine, result.snapshot, "irrelevant")
    assert result.snapshot.pending_turn.question.criterion_ids != first
    assert state_of(result).criterion_progress[first[0]].stop_reason == "NO_PROGRESS"
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot)
    objective = result.public.report.objectives[0]
    assert result.public.is_finished
    assert objective.assessment == Assessment.INSUFFICIENT
    assert objective.stop_reason == "NO_PROGRESS"
    assert objective.criteria[0].assessment == Assessment.INSUFFICIENT
    assert objective.criteria[1].assessment == Assessment.AT
    assert objective.weaknesses == []
    assert objective.study_recommendations == []


def test_criterion_hard_limit_applies_even_when_gaps_keep_changing(setup, monkeypatch):
    provider, engine, _ = setup
    gaps = partial(provider, monkeypatch)
    result = start(engine)
    for index in range(6):
        gaps[:] = [f"Unverified aspect {index}"]
        result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert len(result.snapshot.turns) == 6
    assert state_of(result).assessment == Assessment.INSUFFICIENT
    assert state_of(result).stop_reason == "CRITERION_BUDGET"


def test_skill_completes_before_moving_to_next_skill_even_past_soft_limit(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    gaps = partial(provider, monkeypatch)
    result = start(engine, [skill(), skill("java")])
    first_id = result.snapshot.pending_turn.objective_id
    for index in range(3):
        gaps[:] = [f"Unverified aspect {index}"]
        result = answer(engine, result.snapshot)
        assert result.snapshot.pending_turn.objective_id == first_id
    assert result.snapshot.objectives[first_id].turns_spent == 3
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot)
    assert result.snapshot.objectives[first_id].lifecycle == "CLOSED"
    assert result.snapshot.objectives[first_id].assessment == Assessment.AT
    assert result.snapshot.pending_turn.objective_id != first_id
    result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert all(s.assessment == Assessment.AT for s in result.snapshot.objectives.values())


def test_failing_first_criterion_finishes_second_criterion_of_same_skill_before_switching(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    result = start(engine, [skill("java", importance_weight=0.9, priority=0.6),
                            skill("sql", importance_weight=0.8, priority=0.4)], max_questions=8)
    java_id = result.snapshot.pending_turn.objective_id
    first_criterion = result.snapshot.pending_turn.question.criterion_ids

    # Turn 1 (c1 at target): BELOW -> Turn 2 (c1 at L1 EASIER): BELOW -> c1 diagnosed failure
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    result = answer(engine, result.snapshot, "Sai kiến thức ở tiêu chí 1 mức mục tiêu")
    assert result.snapshot.pending_turn.objective_id == java_id
    assert result.snapshot.pending_turn.action == Action.EASIER
    assert result.snapshot.pending_turn.question.criterion_ids == first_criterion

    result = answer(engine, result.snapshot, "Vẫn sai ở câu chẩn đoán L1 của tiêu chí 1")
    assert result.snapshot.pending_turn.objective_id == java_id
    assert result.snapshot.pending_turn.question.criterion_ids != first_criterion

    # Turn 3 (c2 of java): AT_TARGET -> java closes cleanly as BELOW_TARGET, Turn 4 moves to sql
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot, "Làm đúng hoàn toàn tiêu chí 2 của Java")
    assert result.snapshot.objectives[java_id].lifecycle == "CLOSED"
    assert result.snapshot.objectives[java_id].assessment == Assessment.BELOW
    assert result.snapshot.pending_turn.skill_id == "sql"


def test_skipping_first_criterion_advances_within_same_skill_then_switches(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    result = start(engine, [skill("java", importance_weight=0.9, priority=0.6),
                            skill("sql", importance_weight=0.8, priority=0.4)], max_questions=8)
    java_id = result.snapshot.pending_turn.objective_id
    first_criterion = result.snapshot.pending_turn.question.criterion_ids

    result = answer(engine, result.snapshot, "bỏ qua")
    assert result.snapshot.pending_turn.objective_id == java_id
    assert result.snapshot.pending_turn.question.criterion_ids != first_criterion

    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot, "Giải thích chính xác tiêu chí 2 của Java")
    assert result.snapshot.objectives[java_id].lifecycle == "CLOSED"
    assert result.snapshot.pending_turn.skill_id == "sql"


def test_extension_probe_skips_when_tight_budget_but_runs_when_budget_allows(setup, monkeypatch):
    provider, engine, _ = setup
    provider.criterion_count = 2
    engine.policy = InterviewPolicy(allow_extension_probes=True)
    original = provider.blueprint

    def with_extension(context):
        value = original(context)
        for obj in value:
            obj["extension_depth"] = 3
        return value

    monkeypatch.setattr(provider, "blueprint", with_extension)
    skills = [
        skill("java", importance_weight=0.9, priority=0.6),
        skill("sql", importance_weight=0.8, priority=0.4),
    ]

    # Tight budget (max_questions=5): java uses 2 turns -> remaining=3, extension needs 2, sql needs 2 (3-2 < 2)
    # Must skip extension cleanly (no wasted partial probe) and finish sql at target too.
    tight = start(engine, skills, max_questions=5)
    java_id = tight.snapshot.pending_turn.objective_id
    tight = answer(engine, tight.snapshot)
    tight = answer(engine, tight.snapshot)
    assert tight.snapshot.objectives[java_id].lifecycle == "CLOSED"
    assert tight.snapshot.objectives[java_id].assessment == Assessment.AT
    assert tight.snapshot.objectives[java_id].stop_reason == "SUFFICIENT_EVIDENCE"
    assert tight.snapshot.pending_turn.skill_id == "sql"
    assert tight.snapshot.pending_turn.action == Action.INITIAL

    # Ample budget (max_questions=8): java uses 2 turns -> remaining=6, extension needs 2, sql needs 2 (6-2 >= 2)
    # Runs PROBE_DEEPER immediately on java to reach ABOVE_TARGET before switching to sql.
    ample = start(engine, skills, max_questions=8)
    java_id_ample = ample.snapshot.pending_turn.objective_id
    ample = answer(engine, ample.snapshot)
    ample = answer(engine, ample.snapshot)
    assert ample.snapshot.pending_turn.objective_id == java_id_ample
    assert ample.snapshot.pending_turn.action == Action.DEEPER
    provider.performance = "ABOVE"
    ample = answer(engine, ample.snapshot)
    assert ample.snapshot.pending_turn.objective_id == java_id_ample
    assert ample.snapshot.pending_turn.action == Action.DEEPER
    ample = answer(engine, ample.snapshot)
    assert ample.snapshot.objectives[java_id_ample].lifecycle == "CLOSED"
    assert ample.snapshot.objectives[java_id_ample].assessment == Assessment.ABOVE
    assert ample.snapshot.pending_turn.skill_id == "sql"


@pytest.mark.parametrize("kind", ["multiple_ids", "numbered_requests", "multiple_questions"])
def test_bundled_question_is_rejected_and_regenerated(setup, monkeypatch, kind):
    provider, engine, _ = setup
    provider.criterion_count = 2
    original = provider.question
    calls = []

    def question(context):
        calls.append(json.loads(context))
        result = original(context)
        if len(calls) == 1:
            if kind == "multiple_ids":
                result.criterion_ids.append("unrequested-criterion")
            elif kind == "numbered_requests":
                result.text = "Bài tập:\n1. Hãy viết prompt.\n2. Sau khi AI trả lời, hãy review mã.\n3. Nếu mã sai, hãy sửa lỗi."
            else:
                result.text = "Bạn sẽ viết prompt gì? Bạn review mã thế nào?"
        return result

    monkeypatch.setattr(provider, "question", question)
    initial = start(engine)
    assert initial.public.pending_turn
    if kind == "multiple_questions":
        assert initial.public.pending_turn.question == "Bạn sẽ viết prompt gì?"
        assert len(calls) == 1
    else:
        assert len(calls) == 2
        assert calls[1]["validation_error"]
        assert len(calls[1]["required_question_contract"]["criterion_ids"]) == 1


def test_public_projection_does_not_modify_snapshot(setup):
    _, engine, _ = setup
    snapshot = start(engine).snapshot
    saved = snapshot.model_dump_json()
    report(snapshot)
    assert snapshot.model_dump_json() == saved


def test_criterion_hard_limit_is_not_below_soft_limit():
    from adaptive_questioning.evidence.assessment import CRITERION_SOFT_LIMIT, MAX_TURNS_PER_CRITERION
    assert MAX_TURNS_PER_CRITERION >= CRITERION_SOFT_LIMIT


def test_soft_limit_covers_unasked_criterion_before_returning_to_deep_probe(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    gaps = partial(provider, monkeypatch)
    result = start(engine)
    first = result.snapshot.pending_turn.question.criterion_ids
    for index in range(3):
        gaps[:] = [f"Remaining aspect {index}"]
        result = answer(engine, result.snapshot)
    assert result.snapshot.pending_turn.question.criterion_ids != first
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot)
    assert result.snapshot.pending_turn.question.criterion_ids == first
    result = answer(engine, result.snapshot)
    assert state_of(result).assessment == Assessment.AT
    assert state_of(result).criterion_progress[first[0]].turns_spent == 4


def test_extension_is_requested_separately_for_each_criterion(setup, monkeypatch):
    provider, engine, _ = setup
    provider.criterion_count = 2
    engine.policy = InterviewPolicy(allow_extension_probes=True)
    original = provider.blueprint

    def blueprint(context):
        value = original(context)
        value[0]["extension_depth"] = 3
        return value

    monkeypatch.setattr(provider, "blueprint", blueprint)
    result = start(engine)
    result = answer(engine, result.snapshot)
    result = answer(engine, result.snapshot)
    provider.performance = "ABOVE"
    for _ in range(2):
        assert result.snapshot.pending_turn.action == Action.DEEPER
        assert len(result.snapshot.pending_turn.question.criterion_ids) == 1
        result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert state_of(result).assessment == Assessment.ABOVE
    assert all(p.deeper_spent for p in state_of(result).criterion_progress.values())
    assert all(c.assessment == Assessment.ABOVE for c in result.public.report.objectives[0].criteria)


def test_problem_data_can_contain_numbered_rows_and_code_question_marks():
    from adaptive_questioning.evidence.question_validation import single_question
    assert single_question("Dữ liệu:\n1. alice@example.com\n2. bob@example.com\nBạn kiểm tra dữ liệu này thế nào?")
    assert single_question("Với mẫu `SELECT ? WHERE id = ?`, hãy giải thích cách truyền tham số?")


def test_incomplete_anchor_cannot_be_marked_passed(setup, monkeypatch):
    from adaptive_questioning.evidence.errors import JudgmentUnavailableError
    provider, engine, _ = setup
    initial = start(engine).snapshot
    saved = initial.model_dump_json()
    original = provider.judge

    def invalid(context):
        judgment = original(context)
        judgment.observations[0].unresolved_aspects = ["The essential validation rule is not established"]
        return judgment

    monkeypatch.setattr(provider, "judge", invalid)
    with pytest.raises(JudgmentUnavailableError):
        answer(engine, initial)
    assert initial.model_dump_json() == saved
