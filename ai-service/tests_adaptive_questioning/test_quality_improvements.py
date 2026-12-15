"""Regression tests for mode-aware questioning, hybrid coding judging, clarifications, and fair scoring."""
import json
import re
import shutil

import dspy
import pytest

from adaptive_questioning.evidence.code_runner import CodingSpec, CodingTestCase
from adaptive_questioning.evidence.coding_verification import coding_spec_error
from adaptive_questioning.evidence.dspy_modules import build_judge_inputs
from adaptive_questioning.evidence.models import (
    Action,
    Assessment,
    ClarifyRequest,
    ConversationRequest,
    DialogueMessage,
    InterviewOpening,
    Mode,
    PriorAttemptContext,
    SessionCoaching,
    StartRequest,
    TransitionRequest,
)
from adaptive_questioning.evidence.planning import MODE_PATTERNS
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.reporting import coaching_context
from local_code_runner import LocalSubprocessCodeRunner
from skill_gap.domain.models import JobTask
from test_evidence_workflow import answer, setup, skill, skill_with_task, start


def test_judge_receives_turn_clarifications_and_session_purpose(setup, monkeypatch):
    provider, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="clarify-to-judge",
        skills=[skill("postgresql")],
        config={"session_purpose": "PRACTICE", "max_questions": 2},
    ))
    clarified = engine.clarify(ClarifyRequest(
        snapshot=started.snapshot,
        turn_id=started.snapshot.pending_turn.turn_id,
        expected_state_version=started.snapshot.state_version,
        kind="CLARIFY_PROMPT",
        candidate_question="Có cần xử lý đa vùng địa lý không?",
    ))
    captured_stage1 = []
    original_judge = provider.judge

    def spy_judge(context):
        captured_stage1.append(build_judge_inputs(context))
        return original_judge(context)

    monkeypatch.setattr(provider, "judge", spy_judge)
    answer(engine, clarified.snapshot, "Dùng ràng buộc UNIQUE trên một cụm PostgreSQL duy nhất.")
    assert len(captured_stage1) == 1
    turn_ctx = json.loads(captured_stage1[0]["turn_context"])
    assert turn_ctx["session_purpose"] == "PRACTICE"
    assert len(turn_ctx["turn_clarifications"]) == 1
    assert "đa vùng" in turn_ctx["turn_clarifications"][0]["question"]


def test_coding_partial_failure_runs_hybrid_judge_and_triggers_code_repair(setup, monkeypatch):
    from test_interview_quality_upgrade import LAST_RECORD, start_coding

    provider, engine, _ = setup
    snapshot = start_coding(provider, engine, monkeypatch)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    seen_q_contexts = []
    orig_q = provider.question
    monkeypatch.setattr(provider, "question", lambda ctx: (seen_q_contexts.append(json.loads(ctx)), orig_q(ctx))[1])

    result = answer(engine, snapshot, LAST_RECORD + "\n\nEm dùng dict để đạt O(n).")
    assert result.snapshot.turns[0].judgment.feedback == "Cảm ơn bạn đã chia sẻ câu trả lời."
    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert "failed automated checks" in seen_q_contexts[-1]["question_guidance"]


def test_coding_spec_error_rejects_mismatched_entry_point_and_bad_sql_cases():
    runner = LocalSubprocessCodeRunner()
    missing_py_fn = CodingSpec(
        language="python",
        entry_point="expected_fn",
        starter_code="def other_fn(x):\n    return x\n",
        sample_tests=[CodingTestCase(name="s1", input_data="1", expected_output="1")],
    )
    assert coding_spec_error(missing_py_fn, runner=runner) != ""

    empty_expected = CodingSpec(
        language="python",
        entry_point="ok_fn",
        starter_code="def ok_fn(x):\n    return x\n",
        sample_tests=[CodingTestCase(name="s1", input_data="1", expected_output="   ")],
    )
    assert coding_spec_error(empty_expected, runner=runner) != ""

    bad_sql_case = CodingSpec(
        language="sql",
        setup_sql="CREATE TABLE items(id INT);",
        sample_tests=[CodingTestCase(name="s1", input_data="INSERT INTO missing_table VALUES (1);", expected_output="[[1]]")],
    )
    assert coding_spec_error(bad_sql_case, runner=runner) != ""


def test_behavioral_below_probes_star_followup_instead_of_dropping_to_l1(setup):
    provider, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="behavioral-star-probe",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Intern"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 3},
    ))
    assert started.snapshot.pending_turn is None
    started = engine.converse(ConversationRequest(
        snapshot=started.snapshot,
        message_id=started.snapshot.conversation.message.message_id,
        expected_state_version=started.snapshot.state_version,
        action="SKIP_INTRODUCTION",
    ))
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    next_turn = answer(engine, started.snapshot, "Cả nhóm em cố gắng sửa lỗi trong đêm.")
    assert next_turn.snapshot.pending_turn.action == Action.CLARIFY
    assert next_turn.snapshot.pending_turn.question_depth == 2


def test_mixed_mode_optional_behavioral_and_criteria_aware_budget_allocation(setup):
    provider, engine, _ = setup
    provider.criterion_count = 2
    skills = [
        skill("java", importance_weight=0.95, priority=0.5),
        skill("spring", importance_weight=0.90, priority=0.4),
        skill("sql", importance_weight=0.85, priority=0.3),
        skill("redis", importance_weight=0.80, priority=0.2),
    ]
    res = engine.start(StartRequest(
        session_id="criteria-budget",
        skills=skills,
        config={"max_questions": 10, "include_behavioral_in_mixed": True},
    ))
    queued_skills = [res.snapshot.objectives[oid].objective.skill_id for oid in res.snapshot.queue]
    assert len(queued_skills) == 4
    assert "behavioral_competency" in queued_skills
    assert "redis" not in queued_skills


def test_l1_explicit_inability_offers_a_second_opportunity(setup):
    _, engine, _ = setup
    engine.policy = InterviewPolicy(fallback_depth=1)
    started = start(engine, [skill("postgresql")])
    assert started.snapshot.pending_turn.question_depth == 1
    probe = answer(engine, started.snapshot, "Câu này mình không biết")
    assert probe.snapshot.pending_turn.question.criterion_ids == started.snapshot.pending_turn.question.criterion_ids
    finished = answer(engine, probe.snapshot, "Em không biết.")
    assert finished.public.is_finished
    assert finished.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


def test_l4_design_objective_can_achieve_above_target_via_deeper_probe(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=True)

    def l4_design_blueprint(context):
        entry = json.loads(context)["entries"][0]
        return [{
            "requirement_id": entry["requirement_id"],
            "target_depth": 4,
            "extension_depth": 4,
            "depth_rationale": "Senior system design task",
            "source_excerpt": entry["description"],
            "criteria": [{
                "below_target": "Thiết kế đơn nút không xử lý điểm nghẽn",
                "at_target": "Đề xuất kiến trúc phân tán rõ ràng cùng đánh đổi nhất quán",
                "above_target": "Phân tích chiến lược chịu lỗi đa vùng, backpressure và kế hoạch phục hồi sự cố",
                "task_features": "Thiết kế hệ thống phân tán chịu tải cao",
                "essential": True,
            }],
            "suitable_modes": [{"mode": "DESIGN"}],
            "estimated_seconds": 210,
        }]

    monkeypatch.setattr(provider, "blueprint", l4_design_blueprint)
    task = JobTask(description="Design distributed payment architecture", evidence_spans=["Design distributed payment architecture"], required_level=5)
    initial = start(engine, [skill("architecture", job_tasks=[task])])
    after_target = answer(engine, initial.snapshot, "Dùng outbox pattern, partition theo merchant_id và đánh đổi eventual consistency.")
    assert after_target.snapshot.pending_turn.action == Action.DEEPER
    assert after_target.snapshot.pending_turn.question_depth == 4
    provider.performance = "ABOVE"
    after_ext = answer(engine, after_target.snapshot, "Áp dụng active-active failover, circuit breaker và backpressure ở queue.")
    assert after_ext.public.is_finished
    assert after_ext.public.report.objectives[0].assessment == Assessment.ABOVE
    assert [ev.depth_role for ev in after_ext.public.report.objectives[0].evidence] == ["TARGET", "EXTENSION"]


def test_unclear_stagnation_with_gaps_generates_study_recommendations(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    orig_judge = provider.judge

    def vague_judge(context):
        j = orig_judge(context)
        j.observations[0].unresolved_aspects = ["chưa nêu rõ chiến lược đánh chỉ mục tổng hợp"]
        return j

    monkeypatch.setattr(provider, "judge", vague_judge)
    res = start(engine)
    for _ in range(3):
        res = answer(engine, res.snapshot, "Em sẽ tối ưu truy vấn để chạy nhanh hơn.")
    assert res.public.is_finished
    obj = res.public.report.objectives[0]
    assert obj.stop_reason == "NO_PROGRESS"
    assert any("chỉ mục tổng hợp" in rec for rec in obj.study_recommendations)


def test_practice_hint_requires_independent_transfer_after_retry(setup, monkeypatch):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    started = engine.start(StartRequest(
        session_id="practice-hint-track",
        skills=[skill("postgresql")],
        config={"session_purpose": "PRACTICE", "max_questions": 3},
    ))
    hinted = engine.clarify(ClarifyRequest(
        snapshot=started.snapshot,
        turn_id=started.snapshot.pending_turn.turn_id,
        expected_state_version=started.snapshot.state_version,
        kind="HINT",
    ))
    cid = started.snapshot.pending_turn.question.criterion_ids[0]
    state = next(iter(hinted.snapshot.objectives.values()))
    assert cid in state.hinted_criteria

    retry = answer(engine, hinted.snapshot, "EXPLAIN ANALYZE giúp phát hiện sequential scan.")
    assert retry.snapshot.pending_turn.practice_step == "RETRY"
    assert retry.snapshot.pending_turn.question.text == started.snapshot.pending_turn.question.text
    assert retry.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    original = provider.question

    def new_case(context):
        generated = original(context)
        generated.text = "How would you identify why this sales aggregate suddenly reads the entire orders table?"
        return generated

    monkeypatch.setattr(provider, "question", new_case)
    transfer = answer(engine, retry.snapshot, "EXPLAIN ANALYZE")
    assert transfer.snapshot.pending_turn.practice_step == "TRANSFER"
    assert transfer.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert transfer.snapshot.pending_turn.question.evidence_scope != retry.snapshot.pending_turn.question.evidence_scope
    finished = answer(engine, transfer.snapshot, "I would inspect EXPLAIN ANALYZE for this aggregate.")
    assert finished.public.is_finished
    obj = finished.public.report.objectives[0]
    assert obj.assessment == Assessment.AT
    assert obj.criteria[0].transfer_verified
    assert finished.public.report.turn_reviews[0].level_up_tip


def test_provider_selects_deep_judge_lm_for_l3_l4_and_design_turns(monkeypatch):
    monkeypatch.delenv("OPENROUTER_JUDGE_REASONING_EFFORT", raising=False)
    lm = dspy.LM("openai/gpt-4o-mini", api_key="test-key")
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    assert provider.judge_lm.kwargs["extra_body"] == {"reasoning": {"effort": "none"}}
    assert provider.judge_deep_lm.kwargs["extra_body"] == {"reasoning": {"effort": "low"}}

    l2_tech = json.dumps({"turn": {"question_depth": 2, "mode": "TECHNICAL_EXPLANATION"}})
    l3_debug = json.dumps({"turn": {"question_depth": 3, "mode": "DEBUGGING"}})
    l2_design = json.dumps({"turn": {"question_depth": 2, "mode": "DESIGN"}})
    l2_code_nosandbox = json.dumps({"turn": {"question_depth": 2, "mode": "CODING"}})
    l2_code_sandbox = json.dumps({"turn": {"question_depth": 2, "mode": "CODING"}, "coding_checks": {"passed": 2, "total": 2}})

    assert provider._select_judge_lm(l2_tech) is provider.judge_lm
    assert provider._select_judge_lm(l3_debug) is provider.judge_deep_lm
    assert provider._select_judge_lm(l2_design) is provider.judge_deep_lm
    assert provider._select_judge_lm(l2_code_nosandbox) is provider.judge_deep_lm
    assert provider._select_judge_lm(l2_code_sandbox) is provider.judge_lm


def test_coding_clarify_inherits_coding_spec_prefills_prior_code_and_recovers_without_contradiction(setup, monkeypatch):
    from test_interview_quality_upgrade import FIRST_RECORD, LAST_RECORD, start_coding

    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    snapshot = start_coding(provider, engine, monkeypatch)
    initial_spec = snapshot.pending_turn.question.coding_spec
    assert initial_spec is not None and len(initial_spec.hidden_tests) > 0

    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    after_buggy = engine.respond(TransitionRequest(
        snapshot=snapshot,
        turn_id=snapshot.pending_turn.turn_id,
        expected_state_version=snapshot.state_version,
        candidate_response="Em dùng dict để giữ bản ghi.",
        submitted_code=LAST_RECORD,
    ))
    clarify_turn = after_buggy.snapshot.pending_turn
    assert clarify_turn is not None
    assert clarify_turn.action == Action.CLARIFY
    assert clarify_turn.question.requires_code is True
    assert clarify_turn.question.coding_spec is not None
    assert clarify_turn.question.coding_spec.starter_code == LAST_RECORD.strip()
    assert clarify_turn.question.coding_spec.hidden_tests == initial_spec.hidden_tests

    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    after_fix = engine.respond(TransitionRequest(
        snapshot=after_buggy.snapshot,
        turn_id=clarify_turn.turn_id,
        expected_state_version=after_buggy.snapshot.state_version,
        candidate_response="Em đã sửa để giữ bản ghi đầu tiên.",
        submitted_code=FIRST_RECORD,
    ))
    state = next(iter(after_fix.snapshot.objectives.values()))
    assert state.contradictions == []
    assert after_fix.public.is_finished
    assert after_fix.public.report.objectives[0].assessment == Assessment.AT


def test_behavioral_clarify_recovers_to_at_target_without_contradiction(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    started = engine.start(StartRequest(
        session_id="behavioral-clarify-recovery",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Intern"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 4},
    ))
    started = engine.converse(ConversationRequest(
        snapshot=started.snapshot,
        message_id=started.snapshot.conversation.message.message_id,
        expected_state_version=started.snapshot.state_version,
        action="SKIP_INTRODUCTION",
    ))
    obj_id = started.snapshot.pending_turn.objective_id
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    after_vague = answer(engine, started.snapshot, "Cả nhóm em cố gắng sửa lỗi trong đêm.")
    assert after_vague.snapshot.pending_turn.action == Action.CLARIFY

    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    after_star = answer(
        engine,
        after_vague.snapshot,
        "Em trực tiếp truy vết query gây deadlock bằng pg_stat_activity, tách batch cập nhật và giảm lỗi 500 từ 8% xuống 0%.",
    )
    state = after_star.snapshot.objectives[obj_id]
    assert state.contradictions == []
    assert state.lifecycle == "CLOSED"
    assert state.assessment == Assessment.AT
    if after_star.snapshot.pending_turn is not None:
        assert after_star.snapshot.pending_turn.action != Action.VERIFY


def test_coding_spec_error_oracle_verifies_reference_solution_and_hides_from_public():
    runner = LocalSubprocessCodeRunner()
    valid_spec = CodingSpec(
        language="python",
        entry_point="add_pair",
        starter_code="def add_pair(a, b):\n    pass\n",
        sample_tests=[CodingTestCase(name="s1", input_data="[1, 2]", expected_output="3")],
        hidden_tests=[CodingTestCase(name="h1", input_data='{"a": -5, "b": 5}', expected_output="0")],
        reference_solution="def add_pair(a, b):\n    return a + b\n",
    )
    assert coding_spec_error(valid_spec, runner=runner, strict_reference=True) == ""
    public_dump = valid_spec.to_public().model_dump()
    assert "reference_solution" not in public_dump
    assert "hidden_tests" not in public_dump

    broken_hidden = valid_spec.model_copy(update={
        "hidden_tests": [CodingTestCase(name="bad_h1", input_data="[2, 2]", expected_output="5")],
    })
    assert coding_spec_error(broken_hidden, runner=runner, strict_reference=True) != ""

    disallowed_ref = valid_spec.model_copy(update={
        "reference_solution": "import numpy as np\ndef add_pair(a, b):\n    return int(np.add(a, b))\n",
    })
    assert coding_spec_error(disallowed_ref, runner=runner, strict_reference=True) != ""


def test_blueprint_applies_mode_aware_default_estimated_seconds(setup, monkeypatch):
    monkeypatch.setattr("adaptive_questioning.evidence.workflow.available_coding_languages", lambda: [])
    provider, engine, _ = setup

    def multi_mode_blueprint(context):
        entries = json.loads(context)["entries"]
        routing = {"python": ("CODING", 120), "sql": ("DEBUGGING", 120), "architecture": ("DESIGN", 210)}
        drafts = []
        for entry in entries:
            mode, est = routing[entry["skill_id"]]
            drafts.append({
                "requirement_id": entry["requirement_id"],
                "target_depth": 2,
                "extension_depth": 3,
                "depth_rationale": "Task rationale",
                "source_excerpt": entry["description"],
                "estimated_seconds": est,
                "criteria": [{
                    "below_target": "Chưa đạt",
                    "at_target": "Đạt",
                    "above_target": "Vượt",
                    "task_features": "Tiêu chí cốt lõi",
                    "essential": True,
                }],
                "suitable_modes": [{"mode": mode}],
            })
        return drafts

    monkeypatch.setattr(provider, "blueprint", multi_mode_blueprint)
    res = start(engine, [skill_with_task("python", "Write Python functions"), skill("sql"), skill("architecture")])
    by_skill = {state.objective.skill_id: state.objective.estimated_seconds for state in res.snapshot.objectives.values()}
    assert by_skill["python"] == 240
    assert by_skill["sql"] == 180
    assert by_skill["architecture"] == 210


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed in host test env")
def test_local_js_runner_supports_kwargs_defaults_and_async():
    runner = LocalSubprocessCodeRunner()
    res = runner.execute(
        language="javascript",
        code="async function greet(name, prefix = 'Hi') { return Promise.resolve(`${prefix} ${name}`); }",
        entry_point="greet",
        cases=[
            CodingTestCase(name="kwargs_default", input_data='{"name": "An"}', expected_output='"Hi An"'),
            CodingTestCase(name="kwargs_full", input_data='{"name": "An", "prefix": "Hello"}', expected_output='"Hello An"'),
            CodingTestCase(name="array_args", input_data='["Binh", "Hey"]', expected_output='"Hey Binh"'),
        ],
    )
    assert res.compile_error == ""
    assert res.passed == 3 and res.total == 3


def test_local_python_runner_supports_async_def():
    runner = LocalSubprocessCodeRunner()
    res = runner.execute(
        language="python",
        code="import asyncio\nasync def double_async(x, bonus=1):\n    await asyncio.sleep(0)\n    return x * 2 + bonus\n",
        entry_point="double_async",
        cases=[
            CodingTestCase(name="kwargs_default", input_data='{"x": 4}', expected_output="9"),
            CodingTestCase(name="list_args", input_data="[4, 2]", expected_output="10"),
        ],
    )
    assert res.compile_error == ""
    assert res.passed == 2 and res.total == 2


def test_behavioral_repeated_failures_diagnose_not_demonstrated_and_inability_skips_blank_clarify(setup):
    provider, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="behavioral-full-fail",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Intern"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 6},
    ))
    started = engine.converse(ConversationRequest(
        snapshot=started.snapshot,
        message_id=started.snapshot.conversation.message.message_id,
        expected_state_version=started.snapshot.state_version,
        action="SKIP_INTRODUCTION",
    ))
    obj_id = started.snapshot.pending_turn.objective_id
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    t1 = answer(engine, started.snapshot, "Cả nhóm em cố gắng sửa lỗi chung.")
    assert t1.snapshot.pending_turn.action == Action.CLARIFY
    t2 = answer(engine, t1.snapshot, "Em chỉ hỗ trợ chung chung cùng các bạn.")
    assert t2.snapshot.pending_turn.action == Action.FOLLOW_UP
    t3 = answer(engine, t2.snapshot, "Trong dự án khác em cũng chỉ xem các bạn làm.")
    state = t3.snapshot.objectives[obj_id]
    assert state.lifecycle == "CLOSED"
    assert state.assessment == Assessment.NOT_DEMONSTRATED

    started2 = engine.start(StartRequest(
        session_id="behavioral-inability",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Intern"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 4},
    ))
    started2 = engine.converse(ConversationRequest(
        snapshot=started2.snapshot,
        message_id=started2.snapshot.conversation.message.message_id,
        expected_state_version=started2.snapshot.state_version,
        action="SKIP_INTRODUCTION",
    ))
    obj_id2 = started2.snapshot.pending_turn.objective_id
    after_inability = answer(engine, started2.snapshot, "Em không biết.")
    assert after_inability.snapshot.pending_turn.action == Action.FOLLOW_UP
    after_second_inability = answer(engine, after_inability.snapshot, "Em không biết.")
    state2 = after_second_inability.snapshot.objectives[obj_id2]
    assert state2.lifecycle == "CLOSED"
    assert state2.assessment == Assessment.INSUFFICIENT


def test_coding_reference_solution_flows_into_coaching_and_fallback_review_only_after_finish(setup, monkeypatch):
    provider, engine, _ = setup
    engine.code_runner = LocalSubprocessCodeRunner()
    ref_code = "def add_two(a, b):\n    return a + b\n"
    spec = CodingSpec(
        language="python",
        entry_point="add_two",
        starter_code="def add_two(a, b):\n    pass\n",
        sample_tests=[CodingTestCase(name="s1", input_data="[1, 2]", expected_output="3")],
        hidden_tests=[CodingTestCase(name="h1", input_data="[0, 5]", expected_output="5")],
        reference_solution=ref_code,
    )
    orig_q = provider.question
    monkeypatch.setattr(provider, "question", lambda ctx: orig_q(ctx).model_copy(update={"coding_spec": spec, "requires_code": True}))
    task = JobTask(description="Implement add_two helper function in Python", evidence_spans=["Implement add_two helper function in Python"], required_level=2)
    started = engine.start(StartRequest(
        session_id="coding-ref-coaching",
        skills=[skill("python", job_tasks=[task])],
        config={"max_questions": 1},
    ))
    assert "reference_solution" not in started.public.pending_turn.coding_spec.model_dump()

    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    finished = engine.respond(TransitionRequest(
        snapshot=started.snapshot,
        turn_id=started.snapshot.pending_turn.turn_id,
        expected_state_version=started.snapshot.state_version,
        candidate_response="Em cộng bị nhầm.",
        submitted_code="def add_two(a, b):\n    return a - b\n",
    ))
    assert finished.public.is_finished
    ctx = coaching_context(finished.snapshot)
    assert ctx["turns"][0]["needs_reference"]["verified_reference_code"]["code"] == ref_code.strip()
    review = finished.public.report.turn_reviews[0]
    assert "```python" in review.reference_answer
    assert "return a + b" in review.reference_answer


def test_clarify_passes_coding_contract_and_allows_all_modes_in_assessment(setup, monkeypatch):
    from test_interview_quality_upgrade import start_coding

    provider, engine, _ = setup
    captured_clarify = []
    monkeypatch.setattr(
        provider,
        "clarify_prompt",
        lambda ctx: (captured_clarify.append(json.loads(ctx)), DialogueMessage(text="Bạn hãy trả về danh sách rỗng `[]` khi đầu vào rỗng."))[1],
        raising=False,
    )
    coding_snap = start_coding(provider, engine, monkeypatch)
    clarified = engine.clarify(ClarifyRequest(
        snapshot=coding_snap,
        turn_id=coding_snap.pending_turn.turn_id,
        expected_state_version=coding_snap.state_version,
        kind="CLARIFY_PROMPT",
        candidate_question="Nếu danh sách rỗng thì trả về gì?",
    ))
    assert len(captured_clarify) == 1
    contract = captured_clarify[0]["coding_contract"]
    assert contract["entry_point"] == "deduplicate_events"
    assert contract["hidden_test_names"] == ["keep-first"]
    assert len(contract["sample_tests"]) == 2
    assert len(clarified.public.pending_turn.clarifications) == 1

    explain_task = JobTask(
        description="Explain PostgreSQL MVCC isolation levels",
        evidence_spans=["Explain PostgreSQL MVCC isolation levels"],
        required_level=2,
    )
    tech_started = engine.start(StartRequest(
        session_id="assess-clarify-tech",
        skills=[skill("postgresql", job_tasks=[explain_task])],
        config={"session_purpose": "ASSESSMENT", "focused_question_mode": Mode.TECHNICAL_EXPLANATION},
    ))
    monkeypatch.setattr(provider, "clarify_prompt", lambda ctx: DialogueMessage(
        text="Hãy kiểm tra coding_contract để biết thêm chi tiết."
    ))
    tech_clarified = engine.clarify(ClarifyRequest(
        snapshot=tech_started.snapshot,
        turn_id=tech_started.snapshot.pending_turn.turn_id,
        expected_state_version=tech_started.snapshot.state_version,
        kind="CLARIFY_PROMPT",
        candidate_question="Câu hỏi đang xét hệ đơn nút hay cụm phân tán ạ?",
    ))
    assert len(tech_clarified.public.pending_turn.clarifications) == 1
    assert 'coding_contract' not in tech_clarified.public.pending_turn.clarifications[0].answer
    with pytest.raises(ValueError, match="Luyện tập"):
        engine.clarify(ClarifyRequest(
            snapshot=tech_clarified.snapshot,
            turn_id=tech_clarified.snapshot.pending_turn.turn_id,
            expected_state_version=tech_clarified.snapshot.state_version,
            kind="HINT",
        ))


def test_coding_zero_pass_offers_code_repair_clarify_instead_of_dropping_to_easier(setup, monkeypatch):
    from test_interview_quality_upgrade import start_coding

    provider, engine, _ = setup
    snapshot = start_coding(provider, engine, monkeypatch)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    seen_q_contexts = []
    orig_q = provider.question
    monkeypatch.setattr(provider, "question", lambda ctx: (seen_q_contexts.append(json.loads(ctx)), orig_q(ctx))[1])

    broken_code = "def deduplicate_events(events):\n    return None\n"
    result = engine.respond(TransitionRequest(
        snapshot=snapshot,
        turn_id=snapshot.pending_turn.turn_id,
        expected_state_version=snapshot.state_version,
        candidate_response="",
        submitted_code=broken_code,
    ))
    assert result.snapshot.turns[0].coding_checks.passed == 0
    assert result.snapshot.pending_turn is not None
    assert result.snapshot.pending_turn.action == Action.CLARIFY
    assert result.snapshot.pending_turn.question.coding_spec is not None
    assert result.snapshot.pending_turn.question.coding_spec.starter_code == broken_code.strip()
    assert "failed automated checks" in seen_q_contexts[-1]["question_guidance"]


def test_should_yield_does_not_interrupt_immediate_clarify_at_soft_limit(setup):
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)
    provider.criterion_count = 2
    started = engine.start(StartRequest(
        session_id="no-yield-on-clarify",
        skills=[skill("postgresql", importance_weight=0.9), skill("redis", importance_weight=0.8)],
        config={"max_questions": 10},
    ))
    first_obj = started.snapshot.pending_turn.objective_id
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    t1 = answer(engine, started.snapshot, "Em dùng index.")
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    t2 = answer(engine, t1.snapshot, "Em tạo composite index (status, created_at) phù hợp truy vấn.")
    assert t2.snapshot.pending_turn.objective_id == first_obj
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    t3 = answer(engine, t2.snapshot, "Em kiểm tra sơ qua bằng EXPLAIN.")
    assert t3.snapshot.pending_turn.objective_id == first_obj
    assert t3.snapshot.pending_turn.action == Action.CLARIFY


def test_focus_skill_ids_filters_plan_and_allows_mastered_rehearsal_in_practice(setup):
    _, engine, _ = setup
    res = engine.start(StartRequest(
        session_id="focus-skills",
        skills=[skill("postgresql"), skill("redis"), skill("docker")],
        config={"focus_skill_ids": ["redis"], "max_questions": 6},
    ))
    queued_skills = [res.snapshot.objectives[oid].objective.skill_id for oid in res.snapshot.queue]
    assert queued_skills == ["redis"]
    excluded_reasons = {
        s.objective.skill_id: s.excluded_reason
        for s in res.snapshot.objectives.values()
        if s.lifecycle == "EXCLUDED"
    }
    assert excluded_reasons["postgresql"] == "SKILL_FILTER"
    assert excluded_reasons["docker"] == "SKILL_FILTER"

    practice = engine.start(StartRequest(
        session_id="focus-mastered-practice",
        skills=[skill("postgresql"), skill("redis")],
        prior_attempts=PriorAttemptContext(mastered_skill_ids={"postgresql"}),
        config={"session_purpose": "PRACTICE", "focus_skill_ids": ["postgresql"]},
    ))
    assert not practice.public.is_finished
    assert [practice.snapshot.objectives[oid].objective.skill_id for oid in practice.snapshot.queue] == ["postgresql"]

    with pytest.raises(ValueError, match="kỹ năng đã chọn"):
        engine.start(StartRequest(
            session_id="focus-invalid",
            skills=[skill("postgresql")],
            config={"focus_skill_ids": ["nonexistent_skill"]},
        ))


def test_ai_latency_compensates_deadline_without_extending_finished_session(setup, monkeypatch):
    from adaptive_questioning.evidence import workflow as wf_mod

    _, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="ai-wait-compensation",
        skills=[skill("postgresql"), skill("redis")],
        config={"max_questions": 4, "duration_seconds": 600},
    ))
    initial_deadline = started.snapshot.deadline_at

    ticks = iter([100.0, 114.0])
    monkeypatch.setattr(wf_mod, "monotonic", lambda: next(ticks, 114.0))
    after_clarify = engine.clarify(ClarifyRequest(
        snapshot=started.snapshot,
        turn_id=started.snapshot.pending_turn.turn_id,
        expected_state_version=started.snapshot.state_version,
        kind="CLARIFY_PROMPT",
        candidate_question="Có bao nhiêu dòng dữ liệu?",
    ))
    delta = (after_clarify.snapshot.deadline_at - initial_deadline).total_seconds()
    assert delta == 14


def test_coaching_two_tier_retry_keeps_llm_summary_and_deterministic_reference_answers(setup, monkeypatch):
    provider, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="coaching-two-tier",
        skills=[skill("postgresql")],
        config={"max_questions": 1},
    ))
    coaching_calls = []

    def flaky_coaching(context_str):
        data = json.loads(context_str)
        coaching_calls.append(data)
        if data.get("include_turn_maps"):
            raise ValueError("Truncated JSON on full coaching payload")
        return SessionCoaching(
            overall_summary="Tóm tắt từ tầng compact: bạn cần củng cố phần chỉ mục PostgreSQL.",
            top_strengths=[],
            priority_gaps=["Thiếu lý do chọn cột trong chỉ mục tổng hợp"],
            actionable_study_steps=["Luyện phân tích EXPLAIN ANALYZE trên bảng nhiều cột"],
        )

    monkeypatch.setattr(provider, "session_coaching", flaky_coaching, raising=False)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    finished = answer(engine, started.snapshot, "Em chỉ thêm index vào mọi cột.")
    assert finished.public.is_finished
    assert len(coaching_calls) == 2
    assert coaching_calls[0]["include_turn_maps"] is True
    assert coaching_calls[1]["include_turn_maps"] is False
    assert "tầng compact" in finished.public.report.coaching.overall_summary
    assert finished.public.report.turn_reviews[0].reference_answer


def test_hinted_flag_and_mode_assessment_guidance(setup, monkeypatch):
    from test_interview_quality_upgrade import FIRST_RECORD, start_coding

    assert not re.search(MODE_PATTERNS["CODING"], "Implement CI/CD pipeline for backend services", re.IGNORECASE)
    assert re.search(MODE_PATTERNS["DESIGN"], "Ensure high availability and schema design for orders", re.IGNORECASE)

    provider, engine, _ = setup
    snapshot = start_coding(provider, engine, monkeypatch, session_purpose="PRACTICE", max_questions=1)
    hinted = engine.clarify(ClarifyRequest(
        snapshot=snapshot,
        turn_id=snapshot.pending_turn.turn_id,
        expected_state_version=snapshot.state_version,
        kind="HINT",
    ))
    captured_stage1 = []
    orig_judge = provider.judge
    monkeypatch.setattr(provider, "judge", lambda ctx: (captured_stage1.append(build_judge_inputs(ctx)), orig_judge(ctx))[1])

    finished = engine.respond(TransitionRequest(
        snapshot=hinted.snapshot,
        turn_id=hinted.snapshot.pending_turn.turn_id,
        expected_state_version=hinted.snapshot.state_version,
        candidate_response="",
        submitted_code=FIRST_RECORD,
    ))
    assert finished.public.is_finished
    turn_ctx = json.loads(captured_stage1[0]["turn_context"])
    assert "CODING" in turn_ctx["mode_assessment_guidance"]
    obj_report = finished.public.report.objectives[0]
    assert obj_report.hinted is True
    assert obj_report.criteria[0].hinted is True


@pytest.mark.parametrize("phrase", [
    "Em chưa làm được.", "bỏ qua câu này", "skip", "Tôi không nhớ ạ",
    "Em chưa từng làm phần này và chưa nghĩ ra cách trả lời.",
])
def test_standalone_inability_handles_skip_and_inability_phrases(setup, phrase):
    _, engine, _ = setup
    engine.policy = InterviewPolicy(fallback_depth=1)
    started = start(engine, [skill("postgresql")])
    finished = answer(engine, started.snapshot, phrase)
    assert finished.snapshot.turns[0].judgment.explicit_inability is True
    if phrase not in {"bỏ qua câu này", "skip"}:
        assert finished.snapshot.pending_turn.objective_id == started.snapshot.pending_turn.objective_id
        finished = answer(engine, finished.snapshot, phrase)
    assert finished.public.is_finished
    assert finished.public.report.objectives[0].assessment == Assessment.INSUFFICIENT


def test_local_runner_handles_sql_multi_statement_unordered_and_python_float_set():
    runner = LocalSubprocessCodeRunner()
    sql_res = runner.execute(
        language="sql",
        setup_sql="CREATE TABLE scores(team TEXT, pts REAL); INSERT INTO scores VALUES ('A', 0.1),('B', 0.2),('A', 0.2);",
        code="CREATE INDEX idx_team ON scores(team); SELECT team, SUM(pts) FROM scores GROUP BY team; -- done",
        cases=[CodingTestCase(name="unordered_float", input_data="", expected_output='[["B", 0.2], ["A", 0.3]]')],
    )
    assert sql_res.passed == 1 and sql_res.total == 1, sql_res
