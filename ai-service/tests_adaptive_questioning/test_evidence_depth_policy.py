"""Audit regressions through the real V2 workflow, with deterministic provider outputs."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from adaptive_questioning.evidence.assessment import apply_judgment
from adaptive_questioning.evidence.models import Action, Assessment, Blueprint, InterviewOpening, Mode, Snapshot, StartRequest, SuitableMode
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from adaptive_questioning.evidence.planning import plan, requirements_for
from adaptive_questioning.evidence.planning import BlueprintBuilder
from adaptive_questioning.evidence.answer_scope import narrowing_reason
from adaptive_questioning.evidence.errors import QuestionUnavailableError
from test_evidence_workflow import ScriptedProvider, answer, skill, start


def test_skill_only_depth_uses_its_own_jd_clause_and_preserves_preferences():
    jd = "Có kiến thức về Dockerfile và các bước xây dựng image; ưu tiên ứng viên đã tìm hiểu multi-stage build."
    skills = [skill("dockerfile", jd_skill_name="Dockerfile", jd_evidence_spans=[jd]),
              skill("multi-stage-build", jd_skill_name="multi-stage build", jd_evidence_spans=[jd])]
    req = requirements_for(skills)
    core, preferred = req["dockerfile:inferred"], req["multi-stage-build:inferred"]
    assert core["jd_skill_depth"] == preferred["jd_skill_depth"] == 1
    assert core["description"] == jd.split(";")[0]
    assert preferred["description"] == jd.split("; ")[1]
    assert preferred["requirement_kind"] == "OPTIONAL"
    advanced = skill("java", jd_skill_name="Java", jd_evidence_spans=["Yêu cầu kiến thức chuyên sâu về Java."])
    assert "jd_skill_depth" not in requirements_for([advanced])["java:inferred"]


def test_question_must_preserve_foundation_or_application_even_after_jd_lead_in():
    jd = "Có kiến thức cơ bản về Quarkus hoặc đã tìm hiểu cách xây dựng RESTful API."
    criterion = {"at_target": jd}
    assert narrowing_reason(criterion, jd + " Bạn giải thích Quarkus là gì và nó giúp gì khi xây dựng API?")
    assert narrowing_reason(criterion, jd + " Bạn định nghĩa một endpoint RESTful bằng Java như thế nào?")
    assert narrowing_reason(criterion, jd + " Trong CV, bạn có gọi API. Nếu chuyển sang Quarkus, bạn sẽ tạo endpoint thế nào?")
    assert not narrowing_reason(criterion, jd + " Bạn chọn giải thích Quarkus là gì hoặc mô tả cách tạo một API?")


def test_bare_knowledge_clause_freezes_the_threshold_even_if_provider_proposes_applying_it():
    row = skill("query-optimization", jd_skill_name="tối ưu truy vấn SQL",
                jd_evidence_spans=["Có hiểu biết về tối ưu truy vấn SQL; ưu tiên biết EXPLAIN."])
    objective, = BlueprintBuilder(ScriptedProvider()).build([row]).objectives
    criterion, = objective.criteria
    assert objective.target_depth == 1
    assert criterion.at_target == "Giải thích đúng một khái niệm cơ bản về tối ưu truy vấn SQL hoặc nêu đúng mục đích của nó."
    assert narrowing_reason(criterion.model_dump(), "Bạn đề xuất một cải tiến cụ thể nào cho truy vấn chậm này?")
    old = BlueprintBuilder(ScriptedProvider()).build([row])
    old.objectives[0].criteria[0].at_target = "Đề xuất một cải tiến để truy vấn hoạt động hiệu quả hơn."
    refreshed = BlueprintBuilder(ScriptedProvider()).for_new_session(old.model_copy(deep=True), [row], None)
    assert refreshed.objectives[0].criteria[0].at_target == criterion.at_target
    assert old.objectives[0].criteria[0].at_target.startswith("Đề xuất")


def test_published_revision_is_reused_by_new_interview_without_regenerating(monkeypatch):
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow
    row = skill("dockerfile", jd_skill_name="Dockerfile", jd_evidence_spans=["Có kiến thức về Dockerfile."])
    provider = ScriptedProvider()
    blueprint = BlueprintBuilder(provider).build([row])
    objective, = blueprint.objectives
    objective.criteria[0].at_target = "Giải thích vai trò của Dockerfile trong dự án."

    def unexpected_build(*args, **kwargs):
        pytest.fail("A published rubric must be reused when starting another interview")

    monkeypatch.setattr(BlueprintBuilder, "build", unexpected_build)
    result = EvidenceWorkflow(provider).start(StartRequest(
        session_id="published-profile", skills=[row], blueprint=blueprint, blueprint_revision=1))
    assert result.snapshot.objectives[objective.objective_id].objective == objective
    assert result.snapshot.pending_turn.question.criterion_ids == [objective.criteria[0].criterion_id]


class AuditProvider(ScriptedProvider):
    def __init__(self):
        super().__init__()
        self.contexts = []
        self.proposed_depth = None
        self.extension = None
        self.modes = None
        self.bad_question = None
        self.bad_attempts = 0
        self.fixed_scope = None
        self.feedback_hint = False

    def blueprint(self, context):
        blueprint = super().blueprint(context)
        requirements = json.loads(context)["requirements"]
        for objective in blueprint.objectives:
            requirement = requirements[objective.requirement_id]
            if self.proposed_depth is not None:
                objective.target_depth = self.proposed_depth
                objective.depth_basis = "TASK"
                objective.depth_rationale = "Concrete task thinking demands, independent of job title"
                objective.depth_evidence_spans = [requirement["description"]]
            objective.extension_depth = self.extension
            if self.modes is not None:
                objective.suitable_modes = self.modes
        return blueprint

    def question(self, context):
        values = json.loads(context)
        self.contexts.append(("question", values))
        question = super().question(context)
        if self.fixed_scope:
            question.evidence_scope = self.fixed_scope
        if self.bad_attempts:
            self.bad_attempts -= 1
            if self.bad_question == "mode":
                question.mode = Mode.BEHAVIORAL
            elif self.bad_question == "depth":
                question.depth = 4
            elif self.bad_question == "scope":
                question.evidence_scope = ""
        return question

    def judge(self, context):
        self.contexts.append(("judge", json.loads(context)))
        judgment = super().judge(context)
        judgment.feedback_contains_hint = self.feedback_hint
        return judgment


@pytest.fixture
def audit():
    provider = AuditProvider()
    now = [datetime(2026, 11, 7, tzinfo=timezone.utc)]
    engine = EvidenceWorkflow(provider, clock=lambda: now[0])
    return provider, engine, now


def task_skill(description="Use collections for a bounded task", name="java", **overrides):
    return skill(name, job_tasks=[dict(description=description, required_level=4,
                                     evidence_spans=[description], level_basis="EXPLICIT")], **overrides)


def current(result):
    return result.snapshot.objectives[result.snapshot.pending_turn.objective_id]


def test_l2_starts_directly_without_proficiency_conversion(audit):
    provider, engine, _ = audit
    result = start(engine, [task_skill()])
    assert result.snapshot.pending_turn.question_depth == 2
    assert current(result).objective.target_depth == 2
    assert current(result).objective.depth_basis == "TASK_HEURISTIC"
    question_context = provider.contexts[-1][1]
    assert question_context["required_question_contract"]["depth"] == 2
    assert "Application:" in question_context["depth_definition"]
    assert "depth_definitions" not in question_context
    assert {"required_proficiency", "depth_basis", "depth_rationale", "inferred", "requirement_id", "objective_id"}.isdisjoint(
        question_context["objective"]
    )


def test_wrong_l2_diagnoses_l1_and_l1_success_does_not_pass_target(audit):
    provider, engine, _ = audit
    provider.performance = "BELOW"
    result = answer(engine, start(engine, [task_skill()]).snapshot)
    assert result.snapshot.pending_turn.action == Action.EASIER
    assert result.snapshot.pending_turn.question_depth == 1
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    provider.performance = "AT_TARGET"
    result = answer(engine, result.snapshot, "foundation correct")
    assert result.public.report.objectives[0].assessment == Assessment.BELOW
    assert result.snapshot.pending_turn.action == Action.FOLLOW_UP
    assert result.snapshot.pending_turn.question_depth == 2
    state = next(iter(result.snapshot.objectives.values()))
    assert state.objective.target_depth == 2
    assert {e.question_depth for e in state.evidence_history} == {1, 2}
    result = answer(engine, result.snapshot, "independent application at L2")
    assert result.public.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert result.public.report.objectives[0].study_recommendations


def test_ambiguous_l2_clarifies_same_depth_and_case(audit):
    provider, engine, _ = audit
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    initial = start(engine, [task_skill()])
    scope = initial.snapshot.pending_turn.question.evidence_scope
    result = answer(engine, initial.snapshot, "maybe")
    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert result.snapshot.pending_turn.question_depth == 2
    assert result.snapshot.pending_turn.question.evidence_scope == scope


def test_target_success_stops_without_mandatory_extension(audit):
    provider, engine, _ = audit
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.extension = 3
    result = answer(engine, start(engine, [task_skill()]).snapshot, "ok")
    assert result.public.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert provider.question_number == 1


def extension_run(provider, engine):
    provider.extension = 3
    engine.policy = InterviewPolicy(allow_extension_probes=True)
    result = answer(engine, start(engine, [task_skill()]).snapshot, "target satisfied")
    assert result.snapshot.pending_turn.action == Action.DEEPER
    assert result.snapshot.pending_turn.question_depth == 3
    return result


def test_failed_l3_preserves_established_l2(audit):
    provider, engine, _ = audit
    result = extension_run(provider, engine)
    provider.performance, provider.observation = "BELOW", "CONTRADICTS"
    result = answer(engine, result.snapshot, "extension wrong")
    assert result.public.report.objectives[0].assessment == Assessment.AT
    evidence = result.public.report.objectives[0].evidence
    assert [item.depth_role for item in evidence] == ["TARGET", "EXTENSION"]
    assert len(next(iter(result.snapshot.objectives.values())).evidence_history) == 2
    assert not next(iter(result.snapshot.objectives.values())).contradictions


def test_above_target_requires_predeclared_extension_and_its_evidence(audit):
    provider, engine, _ = audit
    provider.performance = "ABOVE"
    result = answer(engine, start(engine, [task_skill()]).snapshot, "long response at target")
    assert result.public.report.objectives[0].assessment == Assessment.AT
    result = extension_run(provider, engine)
    result = answer(engine, result.snapshot, "higher standard satisfied")
    assert result.public.report.objectives[0].assessment == Assessment.ABOVE


def test_hint_taints_same_criterion_even_on_later_unhinted_question(audit):
    provider, engine, _ = audit
    initial = start(engine, [task_skill()], max_questions_per_objective=2).snapshot
    state = next(iter(initial.objectives.values()))
    state.assisted_criteria = list(initial.pending_turn.question.criterion_ids)
    first = answer(engine, initial, "repeat hinted solution")
    state = next(iter(first.snapshot.objectives.values()))
    assert not state.criterion_results
    assert not any(item.independent for item in state.evidence_history)
    assert state.assessment == Assessment.INSUFFICIENT
    assert first.public.is_finished  # no useful independent criterion remains
    assert state.stop_reason == "NO_INDEPENDENT_CRITERIA_IN_MODE"


def test_feedback_hint_is_not_mistaken_for_independent_followup(audit):
    provider, engine, _ = audit
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    provider.feedback_hint = True
    first = answer(engine, start(engine, [task_skill()]).snapshot, "irrelevant")
    assert not first.public.report.objectives[0].evidence
    assert first.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert first.public.pending_turn is not None
    assert not current(first).assisted_criteria


def test_negative_and_positive_evidence_survive_contradiction(audit):
    provider, engine, _ = audit
    provider.limit_criteria = True
    first = answer(engine, start(engine, [task_skill()]).snapshot)
    key = first.snapshot.turns[0].question.criterion_ids[0]
    first.snapshot.pending_turn.question.criterion_ids = [key]
    provider.performance = "BELOW"
    second = answer(engine, first.snapshot)
    state = current(second)
    assert state.contradictions == [key]
    assert {item.performance for item in state.evidence_history} == {"AT_TARGET", "BELOW"}
    assert second.snapshot.pending_turn.action == Action.VERIFY
    assert second.snapshot.pending_turn.question_depth == state.objective.target_depth
    assert second.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


def test_wrong_answers_can_be_not_demonstrated_without_saying_dont_know(audit):
    provider, engine, _ = audit
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    first = answer(engine, start(engine, [task_skill()]).snapshot, "incorrect application")
    second = answer(engine, first.snapshot, "incorrect foundation reasoning")
    state = next(iter(second.snapshot.objectives.values()))
    assert not second.snapshot.turns[-1].judgment.explicit_inability
    assert state.assessment == Assessment.NOT_DEMONSTRATED


def test_rewording_same_problem_is_not_independent_failure_evidence(audit):
    provider, engine, _ = audit
    provider.performance = "BELOW"
    provider.fixed_scope = "one-same-case"
    first = answer(engine, start(engine, [task_skill()], max_questions_per_objective=2).snapshot)
    second = answer(engine, first.snapshot)
    assert second.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


def test_identical_observation_replay_does_not_grow_ledger(audit):
    _, engine, _ = audit
    result = answer(engine, start(engine, [task_skill()]).snapshot)
    state = next(iter(result.snapshot.objectives.values())).model_copy(deep=True)
    turn = result.snapshot.turns[0]
    count = len(state.evidence_history)
    apply_judgment(state, turn)
    assert len(state.evidence_history) == count


@pytest.mark.parametrize("field", ["mode", "depth", "scope"])
def test_invalid_question_contract_retries_once(audit, field):
    provider, engine, _ = audit
    provider.bad_question, provider.bad_attempts = field, 1
    initial = start(engine, [task_skill()])
    assert provider.question_number == 2
    assert initial.snapshot.pending_turn.question_depth == 2


@pytest.mark.parametrize("field", ["mode", "depth", "scope"])
def test_invalid_question_contract_stops_after_bounded_retry(audit, field):
    provider, engine, _ = audit
    provider.bad_question, provider.bad_attempts = field, 10
    with pytest.raises(QuestionUnavailableError, match="AI chưa tạo được"):
        start(engine, [task_skill()])
    assert provider.question_number == 3


def test_budget_prevents_further_generation_even_if_router_would_verify(audit):
    provider, engine, _ = audit
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    result = answer(engine, start(engine, [task_skill()], max_questions=1).snapshot)
    assert result.public.is_finished
    assert provider.question_number == 1
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


@pytest.mark.parametrize(("task", "expected"), [
    ("Write SQL queries", Mode.CODING),
    ("Diagnose slow SQL queries", Mode.DEBUGGING),
    ("Design relational database schemas", Mode.DESIGN),
    ("Explain database transactions", Mode.TECHNICAL_EXPLANATION),
])
def test_same_skill_selects_mode_from_jd_task(audit, task, expected):
    _, engine, _ = audit
    assert start(engine, [task_skill(task, "sql")]).snapshot.pending_turn.mode == expected


def test_debugging_mode_can_be_l2_without_becoming_coding(audit):
    provider, engine, _ = audit
    provider.proposed_depth = 2
    initial = start(engine, [task_skill("Diagnose a simple query error")])
    assert initial.snapshot.pending_turn.mode == Mode.DEBUGGING
    assert initial.snapshot.pending_turn.question_depth == 2


def test_mixed_uses_task_fit_and_focused_honors_explicit_choice(audit):
    provider, engine, _ = audit
    provider.modes = [SuitableMode(mode=mode) for mode in
                      [Mode.TECHNICAL_EXPLANATION, Mode.DEBUGGING]]
    skills = [task_skill("Diagnose a slow query")]
    mixed = start(engine, skills)
    assert mixed.snapshot.pending_turn.mode == Mode.DEBUGGING
    provider.limit_criteria = True
    focused = start(engine, skills, focused_question_mode=Mode.TECHNICAL_EXPLANATION)
    assert focused.snapshot.config.mode == "FOCUSED"
    assert focused.snapshot.config.max_questions_per_objective == 8
    assert focused.snapshot.pending_turn.mode == Mode.TECHNICAL_EXPLANATION
    followup = answer(engine, focused.snapshot)
    assert followup.snapshot.pending_turn.mode == Mode.TECHNICAL_EXPLANATION


def test_mixed_prefers_essential_coverage_then_diversity(audit):
    provider, engine, _ = audit
    provider.criterion_count = 2
    provider.modes = [SuitableMode(mode=Mode.DESIGN, criterion_indices=[0]),
                      SuitableMode(mode=Mode.DEBUGGING)]
    first = start(engine, [skill("a"), skill("b")])
    assert first.snapshot.pending_turn.mode == Mode.DEBUGGING
    provider.modes[0].criterion_indices = []
    diverse = start(engine, [skill("a"), skill("b")])
    assert {s.selected_mode for s in diverse.snapshot.objectives.values()} == {Mode.DESIGN, Mode.DEBUGGING}


def test_core_skills_reserve_a_followup_before_optional_objectives(audit):
    _, engine, _ = audit
    skills = [task_skill(name="java", importance_weight=0.8, priority=0.3),
              task_skill(name="spring", importance_weight=0.95, priority=0),
              task_skill(name="sql", importance_weight=0.7, priority=0.2),
              task_skill(name="aws", importance_weight=0.65, priority=0.5)]
    skills[2].job_tasks[0].requirement_kind = "OPTIONAL"
    skills[3].job_tasks[0].requirement_kind = "REQUIRED"
    result = start(engine, skills, max_questions=3)
    planned = [result.snapshot.objectives[key].objective.skill_id for key in result.snapshot.queue]
    assert planned == ["java", "spring"]
    aws = next(s for s in result.snapshot.objectives.values() if s.objective.skill_id == "aws")
    assert aws.assessment == Assessment.NOT_ASSESSED
    assert aws.excluded_reason == "PLAN_BUDGET"
    assert not [item for obj in result.public.report.objectives for item in obj.study_recommendations]
    for _ in planned:
        result = answer(engine, result.snapshot)
    assert [turn.skill_id for turn in result.snapshot.turns] == planned


def test_configured_core_threshold_protects_matched_skill_with_only_one_question(audit):
    _, engine, _ = audit
    engine.policy = InterviewPolicy(core_importance=0.8)
    matched = task_skill(name="spring", importance_weight=0.8, priority=0.0,
                         semantic_alignment="MATCH", cv_evidence_spans=["Built Spring REST APIs"])
    missing = task_skill(name="sql", importance_weight=0.79, priority=0.632,
                         semantic_alignment="MISSING")
    matched.job_tasks[0].requirement_kind = "OPTIONAL"
    missing.job_tasks[0].requirement_kind = "REQUIRED"

    result = start(engine, [missing, matched], max_questions=1)

    assert result.snapshot.pending_turn.skill_id == "spring"
    assert len(result.snapshot.queue) == 1


@pytest.mark.parametrize("importance_weight", [0.9, 0.6])
def test_gap_priority_orders_equal_importance_skills_within_each_group(audit, importance_weight):
    _, engine, _ = audit
    skills = [skill("spring", importance_weight=importance_weight, priority=0.0),
              skill("sql", importance_weight=importance_weight, priority=0.4)]
    original = start(engine, skills, max_questions=1)
    assert original.snapshot.pending_turn.skill_id == "sql"

    skills[0].priority, skills[1].priority = skills[1].priority, skills[0].priority
    replanned = start(engine, skills, max_questions=1)
    assert replanned.snapshot.pending_turn.skill_id == "spring"


def test_focused_plan_groups_compatible_tasks_by_skill_then_moves_to_next_skill(audit, monkeypatch):
    provider, engine, _ = audit
    spring = task_skill("Diagnose Spring login failures", "spring", priority=0.6)
    spring.job_tasks += task_skill("Diagnose Spring request latency", "spring").job_tasks
    sql = task_skill("Explain SQL indexes", "sql", importance_weight=0.8, priority=0.4)
    sql.job_tasks += task_skill("Diagnose SQL query timeouts", "sql").job_tasks
    draft_blueprint = provider.blueprint

    def prefer_short_explanations(context):
        draft = draft_blueprint(context)
        for objective in draft.objectives:
            if objective.suitable_modes[0].mode == Mode.TECHNICAL_EXPLANATION:
                objective.estimated_seconds = 30
        return draft

    monkeypatch.setattr(provider, "blueprint", prefer_short_explanations)
    result = start(engine, [spring, sql], max_questions=5, focused_question_mode=Mode.DEBUGGING)
    planned = [result.snapshot.objectives[key].objective for key in result.snapshot.queue]
    assert [objective.skill_id for objective in planned] == ["spring", "spring", "sql"]
    assert planned[2].claim == "Diagnose SQL query timeouts"


def test_skill_first_groups_equal_priority_skills_and_keeps_optional_and_behavioral_after_core_required(audit):
    _, engine, _ = audit
    alpha = task_skill("Write Alpha handlers", "z_alpha", importance_weight=0.8, priority=0.5)
    alpha.job_tasks += task_skill("Debug Alpha timeouts", "z_alpha").job_tasks
    alpha_optional = task_skill("Optimize Alpha caching", "z_alpha").job_tasks[0]
    alpha_optional.requirement_kind = "OPTIONAL"
    alpha.job_tasks.append(alpha_optional)
    beta = task_skill("Write Beta queries", "z_beta", importance_weight=0.8, priority=0.5)
    beta.job_tasks += task_skill("Debug Beta locks", "z_beta").job_tasks
    matched_zero = task_skill("Explain Zeta basics", "z_zeta", importance_weight=0.7, priority=0.0)

    result = engine.start(StartRequest(
        session_id="skill-first-order",
        skills=[alpha, beta, matched_zero],
        config={"max_questions": 12, "duration_seconds": 3600, "include_behavioral_in_mixed": True},
    ))
    planned = [result.snapshot.objectives[key].objective for key in result.snapshot.queue]
    skill_sequence = [obj.skill_id for obj in planned]
    # z_alpha's 2 REQUIRED tasks come together before z_beta's 2 REQUIRED tasks;
    # z_zeta (priority 0.0, weight 0.7) comes before synthesized behavioral_competency;
    # z_alpha's OPTIONAL task stays after all core REQUIRED tasks.
    assert skill_sequence[:4] == ["z_alpha", "z_alpha", "z_beta", "z_beta"]
    assert skill_sequence.index("z_zeta") < skill_sequence.index("behavioral_competency")
    optional_idx = next(i for i, obj in enumerate(planned) if obj.requirement_kind == "OPTIONAL")
    assert optional_idx > skill_sequence.index("z_zeta")


def test_reallocates_supplementary_skills_in_gap_order_after_core_coverage(audit):
    _, engine, _ = audit
    skills = [skill("core", importance_weight=0.9, priority=0),
              skill("smaller-gap", importance_weight=0.6, priority=0.1),
              skill("larger-gap", importance_weight=0.5, priority=0.4)]
    result = start(engine, skills, max_questions=3)
    assert [result.snapshot.objectives[key].objective.skill_id for key in result.snapshot.queue] == ["core"]

    restored = Snapshot.model_validate_json(result.snapshot.model_dump_json())
    result = answer(engine, restored)
    assert result.snapshot.pending_turn.skill_id == "larger-gap"
    result = answer(engine, result.snapshot)
    assert result.snapshot.pending_turn.skill_id == "smaller-gap"


def test_retake_skips_mastered_skill_even_if_it_has_the_highest_weight(audit):
    _, engine, _ = audit
    skills = [task_skill(name="java", importance_weight=0.95),
              task_skill(name="sql", importance_weight=0.85),
              task_skill(name="redis", importance_weight=0.80)]
    result = engine.start(StartRequest(
        session_id="retake", skills=skills, config={"max_questions": 3},
        prior_attempts={"mastered_skill_ids": ["java"]},
    ))

    assert [result.snapshot.objectives[key].objective.skill_id for key in result.snapshot.queue] == ["sql", "redis"]
    java = next(state for state in result.snapshot.objectives.values() if state.objective.skill_id == "java")
    assert java.excluded_reason == "SKILL_ALREADY_MASTERED"
    assert java.assessment == Assessment.NOT_ASSESSED
    for _ in range(2):
        result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert result.public.report.termination_reason == "PLAN_COMPLETE"
    assert [turn.skill_id for turn in result.snapshot.turns] == ["sql", "redis"]


@pytest.mark.parametrize("focused", [False, True])
def test_retake_finishes_when_all_compatible_skills_were_mastered(audit, monkeypatch, focused):
    provider, engine, _ = audit
    skills = [task_skill("Write Java functions to validate order totals", "java")]
    config = {}
    if focused:
        skills.append(task_skill("Explain Redis cache expiration", "redis"))
        config["focused_question_mode"] = Mode.CODING
    monkeypatch.setattr(engine, "_generate_opening", lambda _: pytest.fail("No opening should be generated"))

    result = engine.start(StartRequest(
        session_id="mastered", skills=skills, config=config, opening=InterviewOpening(),
        prior_attempts={"mastered_skill_ids": ["java"]},
    ))

    assert result.public.is_finished
    assert result.public.pending_turn is None
    assert result.public.report.termination_reason == "ALL_COMPATIBLE_SKILLS_MASTERED"
    assert provider.question_number == 0
    if focused:
        redis = next(state for state in result.snapshot.objectives.values() if state.objective.skill_id == "redis")
        assert redis.excluded_reason == "MODE_FILTER"


def test_followup_reserve_and_early_finish_reallocate_to_unasked_objectives(audit):
    _, engine, _ = audit
    skills = [skill(str(i), importance_weight=0.5) for i in range(4)]
    result = start(engine, skills, max_questions=4)
    assert len(result.snapshot.queue) == 2  # ceil(4 * .3) held for follow-ups
    for _ in range(4):
        result = answer(engine, result.snapshot)
    assert result.public.is_finished
    assert all(s.assessment == Assessment.AT for s in result.snapshot.objectives.values())


def test_mixed_assessment_finishes_active_skill_with_clarification_before_switching(audit):
    provider, engine, _ = audit
    skills = [task_skill(f"Explain the failure scenario for service {i}", f"service-{i}",
                         importance_weight=0.4, priority=(8 - i) / 10)
              for i in range(4)]
    snapshot = start(engine, skills, max_questions=10, duration_seconds=1800).snapshot
    blueprint = Blueprint(objectives=[state.objective for state in snapshot.objectives.values()])
    for row in skills:
        task = row.job_tasks[0]
        task.requirement_kind = "REQUIRED"
        task.source_outcomes = task.evidence_spans
    for objective in blueprint.objectives:
        objective.requirement_kind = "REQUIRED"
    snapshot.objectives, snapshot.queue = plan(blueprint, skills, snapshot.config, snapshot.policy)
    assert [snapshot.objectives[oid].objective.skill_id for oid in snapshot.queue] == [
        "service-0", "service-1", "service-2", "service-3",
    ]
    snapshot.pending_turn = None
    engine._ask(snapshot, Action.INITIAL)

    # Turn 1 on service-0 is UNCLEAR -> Turn 2 immediately asks CLARIFY on service-0 (never jumps to service-1)
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    snapshot = answer(engine, snapshot, "Em chỉ giải thích được một phần.").snapshot
    assert snapshot.pending_turn.skill_id == "service-0"
    assert snapshot.pending_turn.action == Action.CLARIFY

    # Turn 2 passes service-0 -> service-0 closes, Turn 3 transitions cleanly to service-1
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    snapshot = answer(engine, snapshot, "Khi timeout xảy ra, em bật circuit breaker và fallback cache.").snapshot
    assert snapshot.pending_turn.skill_id == "service-1"
    assert snapshot.pending_turn.action == Action.INITIAL

    # Legacy snapshots with persisted first_pass_required=True still deserialize cleanly
    legacy_payload = json.loads(snapshot.model_dump_json())
    first_obj_key = next(iter(legacy_payload["objectives"]))
    legacy_payload["objectives"][first_obj_key]["first_pass_required"] = True
    restored = Snapshot.model_validate(legacy_payload)
    assert restored.objectives[first_obj_key].first_pass_required is True


def test_ambiguous_jd_is_inferred_with_configurable_fallback_and_no_title_mapping(audit):
    _, engine, _ = audit
    engine.policy = InterviewPolicy(fallback_depth=1)
    initial = start(engine, [skill(jd_evidence_spans=["Senior Java developer"])])
    obj = current(initial).objective
    assert obj.target_depth == 1
    assert "inferred" not in obj.model_dump()
    assert obj.depth_basis == "CONFIGURED_FALLBACK"
    explicit = start(engine, [task_skill(jd_evidence_spans=["Senior Java developer"])])
    assert current(explicit).objective.target_depth == 2


def test_policy_and_target_survive_recovery_and_cannot_change_mid_session(audit):
    provider, engine, _ = audit
    provider.limit_criteria = True
    original = start(engine, [task_skill()]).snapshot
    restored = Snapshot.model_validate_json(original.model_dump_json())
    engine.policy = InterviewPolicy(fallback_depth=4, min_failure_contexts=5)
    result = answer(engine, restored)
    assert current(result).objective.target_depth == 2
    assert result.snapshot.policy.min_failure_contexts == 2
    judge_context = next(values for kind, values in provider.contexts if kind == "judge")
    assert "candidate_proficiency" not in judge_context
    assert judge_context["objective"]["target_depth"] == 2
    assert {"required_proficiency", "depth_basis", "depth_rationale", "inferred", "requirement_id", "objective_id"}.isdisjoint(
        judge_context["objective"]
    )
    provider.limit_criteria = False
    answer(engine, result.snapshot)
    second_judge = next(values for kind, values in reversed(provider.contexts) if kind == "judge")
    assert all("judgment" not in t and set(t) == {"action", "question_depth", "question", "evidence_scope", "answer"}
               for t in second_judge["prior_turns"])


def test_policy_rejects_invalid_depth_and_retired_fields():
    from pydantic import ValidationError
    with pytest.raises(ValueError):
        InterviewPolicy(fallback_depth=5)
    with pytest.raises(ValueError):
        InterviewPolicy(fallback_depth=0)
    assert set(InterviewPolicy.model_fields) == {
        "fallback_depth", "core_importance", "reserve_followup_fraction",
        "min_failure_contexts", "allow_extension_probes",
    }
    with pytest.raises(ValidationError):
        InterviewPolicy.model_validate({
            "version": "criterion-policy-2",
            "fallback_depth": 3,
            "generation_attempts": 2,
            "judgment_attempts": 2,
            "criterion_soft_limit": 3,
            "max_turns_per_criterion": 6,
            "max_stagnant_turns": 2,
            "depth_patterns": {"design": 4},
            "mode_patterns": {"CODING": "write"},
            "seniority_fallback_depths": {"senior": 3},
        })


def test_api_carries_action_depth_evidence_and_recovery_through_response(audit):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from adaptive_questioning.evidence.models import StartRequest
    from adaptive_questioning.evidence.routes import router

    provider, engine, _ = audit
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    with TestClient(app) as client:
        response = client.post('/api/v2/interview/start', json=StartRequest(
            session_id="api-depth", skills=[task_skill()]).model_dump(mode="json"))
        initial = response.json()
        assert response.status_code == 200
        provider.performance = "BELOW"
        response = client.post('/api/v2/interview/respond', json={
            "snapshot": initial["snapshot"], "turn_id": initial["public"]["pending_turn"]["turn_id"],
            "expected_state_version": 1, "candidate_response": "incorrect application",
        })
        assert response.status_code == 200
        updated = response.json()
        pending = updated["snapshot"]["pending_turn"]
        assert (pending["action"], pending["question_depth"]) == ("ASK_EASIER", 1)
        assert pending["mode"] == initial["snapshot"]["pending_turn"]["mode"]
        assert set(pending["question"]) == {"text", "criterion_ids", "evidence_scope", "requires_code", "coding_spec"}
        restored = Snapshot.model_validate(updated["snapshot"])
        state = next(iter(restored.objectives.values()))
        assert state.objective.target_depth == 2
        assert state.evidence_history[0].response_excerpt == "incorrect application"
        assert state.evidence_history[0].question_depth == 2
        stopped = client.post('/api/v2/interview/stop', json=updated["snapshot"])
        assert stopped.status_code == 200
        assert stopped.json()["public"]["report"]["objectives"][0]["assessment"] == "INSUFFICIENT_EVIDENCE"


def test_complete_java_backend_intern_session_uses_followup_then_next_objective(audit):
    provider, engine, _ = audit
    provider.limit_criteria = True
    java = task_skill("Implement duplicate ID removal using Java Collections", "java")
    java.job_tasks[0].required_level = 2
    java.jd_evidence_spans = ["Java Backend Intern"]
    sql = task_skill("Write SQL queries for filtered records", "sql", importance_weight=0.8)
    sql.job_tasks[0].required_level = 2
    initial = start(engine, [java, sql])
    assert initial.snapshot.pending_turn.skill_id == "java"
    assert initial.snapshot.pending_turn.question_depth == 2
    result = answer(engine, initial.snapshot, "new HashSet<>(List.of(7, 7, 9))")
    assert result.snapshot.pending_turn.action == Action.FOLLOW_UP
    assert result.snapshot.pending_turn.question_depth == 2
    assert result.snapshot.pending_turn.skill_id == "java"
    provider.limit_criteria = False
    result = answer(engine, result.snapshot, "Set removes duplicate IDs, average membership cost is O(1)")
    assert result.snapshot.pending_turn.action == Action.INITIAL  # NEXT_OBJECTIVE is a transition, not a generated question
    assert result.snapshot.pending_turn.skill_id == "sql"
    assert result.snapshot.pending_turn.mode == Mode.CODING
    result = answer(engine, result.snapshot, "SELECT id FROM events WHERE status = 'active'")
    assert result.snapshot.pending_turn.skill_id == "sql"
    result = answer(engine, result.snapshot, "The WHERE predicate selects only active rows")
    assert result.public.is_finished
    assert all(obj.assessment == Assessment.AT for obj in result.public.report.objectives)
    assert all(turn.question_depth == 2 for turn in result.snapshot.turns)


def test_generator_cannot_substitute_unrelated_mode_for_jd_task(audit):
    provider, engine, _ = audit
    provider.modes = [SuitableMode(mode=Mode.DESIGN)]
    from adaptive_questioning.evidence.errors import BlueprintUnavailableError
    with pytest.raises(BlueprintUnavailableError) as failure:
        start(engine, [task_skill("Diagnose slow SQL queries", "sql")])
    assert "JD task intent" in str(failure.value.__cause__)


def test_missing_essential_in_chosen_mode_stops_with_explicit_reason(audit):
    provider, engine, _ = audit
    provider.criterion_count = 2
    provider.modes = [SuitableMode(mode=Mode.DEBUGGING, criterion_indices=[0])]
    result = answer(engine, start(engine).snapshot)
    assert result.public.is_finished
    obj = result.public.report.objectives[0]
    assert obj.assessment == Assessment.INSUFFICIENT
    assert obj.stop_reason == "NO_INDEPENDENT_CRITERIA_IN_MODE"
    assert sum(criterion.assessment == Assessment.NOT_ASSESSED for criterion in obj.criteria) == 1


def test_first_question_generation_preserves_candidate_time(audit):
    provider, engine, now = audit
    original = provider.question

    def slow_question(context):
        question = original(context)
        now[0] += timedelta(hours=1)
        return question

    provider.question = slow_question
    result = start(engine)
    assert not result.public.is_finished and result.public.pending_turn
    assert result.public.deadline_at == now[0] + timedelta(seconds=result.public.config.duration_seconds)
    assert result.public.report.objectives[0].assessment == Assessment.NOT_ASSESSED


def test_operator_policy_configuration_is_validated_and_frozen_in_snapshot(monkeypatch, audit):
    from adaptive_questioning.evidence.policy_config import configured_policy
    monkeypatch.setenv("EVIDENCE_POLICY_JSON", '{"fallback_depth":1,"reserve_followup_fraction":0.5}')
    policy = configured_policy()
    _, engine, _ = audit
    engine.policy = policy
    initial = start(engine)
    assert initial.snapshot.policy.reserve_followup_fraction == 0.5
    assert initial.snapshot.pending_turn.question_depth == 1
    monkeypatch.setenv("EVIDENCE_POLICY_JSON", '{"fallback_depth":5}')
    with pytest.raises(ValueError):
        configured_policy()


def test_rubric_fingerprint_is_stable_across_questions_but_detects_standard_changes(audit):
    from adaptive_questioning.evidence.planning import rubric_fingerprint
    provider, engine, _ = audit
    provider.limit_criteria = True
    initial = start(engine, [task_skill()])
    fingerprint = rubric_fingerprint(current(initial).objective)
    followup = answer(engine, initial.snapshot)
    assert rubric_fingerprint(current(followup).objective) == fingerprint
    modified = current(followup).objective.model_copy(deep=True)
    modified.criteria[0].at_target = "A materially different standard"
    assert rubric_fingerprint(modified) != fingerprint


def test_multiple_objectives_same_skill_keep_independent_evidence_ledgers(audit):
    _, engine, _ = audit
    tasks = [dict(description=text, required_level=3, evidence_spans=[text])
             for text in ["Write SQL queries", "Diagnose slow SQL queries"]]
    initial = start(engine, [skill(job_tasks=tasks)])
    first_id = initial.snapshot.pending_turn.objective_id
    first = answer(engine, initial.snapshot, "first objective finding")
    second_id = first.snapshot.pending_turn.objective_id
    assert second_id != first_id
    second = answer(engine, first.snapshot, "second objective finding")
    states = second.snapshot.objectives
    assert all(e.response_excerpt == "first objective finding" for e in states[first_id].evidence_history)
    assert all(e.response_excerpt == "second objective finding" for e in states[second_id].evidence_history)
    assert set(e.turn_id for e in states[first_id].evidence_history).isdisjoint(
        e.turn_id for e in states[second_id].evidence_history)


def test_local_cap_prevents_contradiction_probe_generation(audit):
    provider, engine, _ = audit
    provider.limit_criteria = True
    first = answer(engine, start(engine, [task_skill()], max_questions_per_objective=2).snapshot)
    key = first.snapshot.turns[0].question.criterion_ids[0]
    first.snapshot.pending_turn.question.criterion_ids = [key]
    provider.performance = "BELOW"
    second = answer(engine, first.snapshot)
    assert second.public.is_finished
    assert provider.question_number == 2
    state = next(iter(second.snapshot.objectives.values()))
    assert state.contradictions == [key]
    assert state.stop_reason == "LOCAL_BUDGET"
    assert state.assessment == Assessment.INSUFFICIENT


def test_minh_java_backend_intern_full_walkthrough(audit):
    provider, engine, _ = audit
    provider.criterion_counts = {"java": 1, "spring": 2, "sql": 2, "aws": 1}
    java = task_skill("Use Java Collections to store unique user IDs and check membership", "java",
                      importance_weight=0.95, priority=0.38)
    spring = task_skill("Develop Spring Boot REST API request validation and error handling", "spring",
                        importance_weight=0.90, priority=0.36)
    sql = task_skill("Write SQL queries and apply indexing for order history", "sql",
                     importance_weight=0.80, priority=0.32)
    aws = task_skill("Explain basic AWS cloud concepts", "aws",
                     importance_weight=0.20, priority=0.16)
    aws.job_tasks[0].requirement_kind = "OPTIONAL"

    # Configure max_questions=8 so the 3 core skills get interviewed and optional AWS stays in reserve
    res = start(engine, [java, spring, sql, aws], max_questions=8, duration_seconds=1080, max_questions_per_objective=3)
    planned_skills = [res.snapshot.objectives[oid].objective.skill_id for oid in res.snapshot.queue]
    assert planned_skills == ["java", "spring", "sql"]

    # --- Skill 1: Java (Turn 1 L2 BELOW -> Turn 2 L1 AT_TARGET -> Turn 3 L2 AT_TARGET) ---
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("java", Action.INITIAL, 2)
    provider.performance = "BELOW"
    res = answer(engine, res.snapshot, "Em chọn ArrayList vì nó có thể lưu danh sách user ID và dùng contains để kiểm tra.")
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("java", Action.EASIER, 1)

    provider.performance = "AT_TARGET"
    res = answer(engine, res.snapshot, "Set không cho phép phần tử trùng lặp, còn List có thể chứa phần tử trùng. Nên dùng HashSet.")
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("java", Action.FOLLOW_UP, 2)

    provider.limit_criteria = True
    res = answer(engine, res.snapshot, "HashSet sử dụng hashing nên tìm kiếm trung bình O(1), còn ArrayList duyệt từng phần tử nên O(n).")

    # --- Skill 2: Spring Boot (Turn 4 L2 INITIAL c1 -> Turn 5 L2 FOLLOW_UP c2) ---
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("spring", Action.INITIAL, 2)
    res = answer(engine, res.snapshot, "Em dùng Bean Validation, đặt @Min(1) cho quantity trong DTO và @Valid, trả 400 Bad Request.")
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("spring", Action.FOLLOW_UP, 2)

    res = answer(engine, res.snapshot, "Em kiểm tra @ControllerAdvice và @ExceptionHandler cho MethodArgumentNotValidException để trả 400.")

    # --- Skill 3: SQL (Turn 6 L2 INITIAL c1 -> Turn 7 L2 FOLLOW_UP c2 UNCLEAR -> Turn 8 L2 CLARIFY c2 inability) ---
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("sql", Action.INITIAL, 2)
    res = answer(engine, res.snapshot, "Em dùng SELECT với WHERE user_id và ORDER BY created_at DESC rồi LIMIT 10.")
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("sql", Action.FOLLOW_UP, 2)

    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    res = answer(engine, res.snapshot, "Em sẽ tạo index cho cột user_id.")
    assert (res.snapshot.pending_turn.skill_id, res.snapshot.pending_turn.action, res.snapshot.pending_turn.question_depth) == ("sql", Action.CLARIFY, 2)

    provider.inability = True
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    res = answer(engine, res.snapshot, "Em chưa tìm hiểu kỹ về composite index nên chưa biết khi nào nên dùng.")

    assert res.public.is_finished
    by_skill = {obj.skill_id: obj for obj in res.public.report.objectives}
    assert by_skill["java"].assessment == Assessment.AT
    assert by_skill["java"].study_recommendations
    assert by_skill["spring"].assessment == Assessment.AT
    assert not by_skill["spring"].study_recommendations
    assert by_skill["sql"].strengths and by_skill["sql"].weaknesses and by_skill["sql"].study_recommendations
    assert by_skill["aws"].assessment == Assessment.NOT_ASSESSED
    assert not by_skill["aws"].study_recommendations
    all_study = [item for obj in res.public.report.objectives for item in obj.study_recommendations]
    assert len(all_study) >= 2
