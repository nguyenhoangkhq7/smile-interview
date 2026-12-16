"""Offline behavioural tests for Pure Calibrated V1 workflow, atomic transitions, scope, and API contracts."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.errors import JudgmentUnavailableError
from adaptive_questioning.evidence.models import (
    Action,
    Assessment,
    Blueprint,
    BlueprintRequest,
    InterviewConfig,
    InterviewSkill,
    Judgment,
    Mode,
    Observation,
    Question,
    Snapshot,
    StartRequest,
    SuitableMode,
    TransitionRequest,
    default_unknown_seniority,
)
from adaptive_questioning.evidence.planning import MODE_PATTERNS
from adaptive_questioning.evidence.provider import CalibratedReview
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow


class ScriptedProvider:
    def __init__(self):
        self.observation = "SUPPORTS"
        self.performance = "AT_TARGET"
        self.gap_cause = "PREREQUISITE"
        self.limit_criteria = False
        self.invalid_quote = False
        self.fail_question = False
        self.question_number = 0
        self.resolve = False
        self.inability = False
        self.criterion_count = 1
        self.criterion_counts = {}

    def blueprint(self, context):
        entries = json.loads(context)["entries"]
        drafts = []
        for entry in entries:
            count = self.criterion_counts.get(entry["skill_id"], 2 if self.limit_criteria else self.criterion_count)
            desc = entry["description"]
            modes = [
                mode for mode, pattern in MODE_PATTERNS.items()
                if not desc.startswith("Đánh giá kiến thức thực hành ") and re.search(pattern, desc, re.IGNORECASE)
            ] or [Mode.DEBUGGING.value]
            if not entry.get("coding_allowed"):
                modes = [m for m in modes if m != Mode.CODING.value] or [Mode.DEBUGGING.value]
            drafts.append({
                "requirement_id": entry["requirement_id"],
                "target_depth": entry["target_depth"],
                "depth_rationale": "Đánh giá theo yêu cầu kỹ thuật của nhiệm vụ.",
                "extension_depth": None,
                "source_excerpt": (entry["jd_evidence_spans"][0] if entry.get("jd_evidence_spans") else desc),
                "criteria": [
                    {
                        "below_target": f"Chưa đáp ứng đúng tiêu chí {i + 1}.",
                        "at_target": f"Thực hiện chính xác tiêu chí {i + 1} theo đề bài.",
                        "above_target": f"Phân tích đầy đủ đánh đổi và giới hạn cho tiêu chí {i + 1}.",
                        "task_features": entry["complexity_definition"],
                        "essential": True,
                    }
                    for i in range(count)
                ],
                "suitable_modes": [{"mode": m} for m in modes],
                "estimated_seconds": 160,
            })
        return drafts

    def question(self, context):
        if self.fail_question:
            raise RuntimeError("simulated generator outage")
        values = json.loads(context)
        self.question_number += 1
        contract = values["required_question_contract"]
        ids = contract["criterion_ids"]
        action = values.get("action")
        if action == Action.CLARIFY and ids[0].endswith(":c1"):
            text = f"Ở bước xử lý vừa nêu, bạn hãy làm rõ cụ thể hơn tiêu chí phân biệt cho trường hợp {self.question_number}?"
        else:
            tasks = [
                "Cache dùng khóa profile cho mọi user nên B đọc được dữ liệu A. Nguyên nhân trực tiếp là gì?",
                "Một vòng lặp duyệt n phần tử, mỗi lượt làm một phép cộng. Chi phí thời gian phụ thuộc n thế nào?",
                "API trả JSON có items nhưng client đọc data rồi mặc định thành []. Vì sao giao diện không hiện bản ghi?",
                "Hai giao dịch giữ khóa A và B theo thứ tự ngược nhau rồi chờ vô hạn. Cơ chế nào gây ra sự chờ này?",
                "Một request cũ về sau request mới và mọi response đều ghi state. Vì sao kết quả cũ xuất hiện cuối cùng?",
                "Bảng events có id 1 active, id 2 inactive. SELECT id WHERE status='active' trả tập kết quả nào?",
                "HashSet được thêm lần lượt 7, 7, 9. Có bao nhiêu phần tử sau ba lần thêm?",
                "Callback dùng biến đếm chụp lúc khởi tạo dù giá trị hiện tại đã tăng. Vì sao log luôn hiển thị 0?",
                "Máy chủ chỉ cho phép GET nhưng client gửi POST và nhận 405. Nguyên nhân phản hồi đó là gì?",
                "Giá trị n là 0 và vòng lặp kiểm tra i<n từ i=0. Có bao nhiêu lượt lặp được thực hiện?",
                "Một chỉ mục duy nhất đã chứa email A, thao tác chèn lại A bị từ chối. Ràng buộc nào gây ra kết quả này?",
                "Một tiến trình mở file rồi thoát khỏi hàm trước khi đóng. Tài nguyên nào cần được giải phóng?",
            ]
            text = tasks[(self.question_number - 1) % len(tasks)]
        return Question(
            text=text,
            criterion_ids=ids[:1] if self.limit_criteria else ids,
            mode=contract["mode"],
            depth=contract["depth"],
            difficulty=contract["difficulty"],
            evidence_role=contract["evidence_role"],
            variant_id=contract["variant_id"],
            evidence_scope=contract.get("evidence_scope", f"incident-{self.question_number}"),
        )

    def review_question(self, context):
        values = json.loads(context)
        contract = values["variant_contract"]
        return CalibratedReview(
            verdict="ALIGNED",
            reason="",
            observed_depth=contract["depth"],
            observed_difficulty=min(3, max(1, contract["difficulty"])),
            depth_evidence="Khớp dạng hành vi yêu cầu.",
            difficulty_evidence=contract.get("task_features", "Phù hợp độ phức tạp"),
            required_checks=[contract.get("expected_evidence", "Đáp ứng tiêu chí.")],
        )

    def judge(self, context):
        values = json.loads(context)
        answer = values["turn"]["answer"]
        return Judgment(
            gap_cause=self.gap_cause if self.performance == "BELOW" else None,
            observations=[
                Observation(
                    criterion_id=key,
                    response_excerpt="invented evidence" if self.invalid_quote else answer,
                    observation=self.observation,
                    performance=self.performance,
                    rationale="Nhận định dựa trên bằng chứng nguyên văn của ứng viên.",
                    resolves_contradiction=self.resolve,
                )
                for key in values["turn"]["question"]["criterion_ids"]
            ],
            feedback="Cảm ơn bạn đã chia sẻ câu trả lời.",
            explicit_inability=self.inability,
            inability_excerpt=answer if self.inability else "",
        )


def skill(name="postgresql", **overrides):
    values = dict(jd_skill_id=name, required_proficiency=4, priority=0, importance_weight=0.9)
    return InterviewSkill(**(values | overrides))


def skill_with_task(name, description, **overrides):
    return skill(name, job_tasks=[dict(description=description, evidence_spans=[description], required_level=2)], **overrides)


@pytest.fixture
def setup():
    provider = ScriptedProvider()
    now = [datetime(2026, 11, 7, tzinfo=timezone.utc)]
    engine = EvidenceWorkflow(provider, clock=lambda: now[0])
    return provider, engine, now


def start(engine, skills=None, **config):
    return engine.start(StartRequest(session_id="test", skills=skills or [skill()], config=InterviewConfig(**config)))


def answer(engine, snapshot, text="EXPLAIN ANALYZE"):
    return engine.respond(TransitionRequest(
        snapshot=snapshot,
        turn_id=snapshot.pending_turn.turn_id,
        expected_state_version=snapshot.state_version,
        candidate_response=text,
    ))


def test_interaction_mode_defaults_and_persists_voice(setup, monkeypatch):
    provider, engine, _ = setup
    assert InterviewConfig().interaction_mode == "TEXT"
    with pytest.raises(ValueError):
        InterviewConfig(interaction_mode="VIDEO")
    seen, judged = [], []
    original = provider.question
    original_judge = provider.judge

    def capture(context):
        seen.append(json.loads(context)["interaction_mode"])
        return original(context)

    def capture_judge(context):
        judged.append(json.loads(context))
        return original_judge(context)

    monkeypatch.setattr(provider, "question", capture)
    monkeypatch.setattr(provider, "judge", capture_judge)
    first = start(engine, interaction_mode="VOICE")
    assert first.public.config.interaction_mode == "VOICE"
    assert first.snapshot.config.interaction_mode == "VOICE"
    result = answer(engine, first.snapshot)
    assert result.public.config.interaction_mode == "VOICE"
    assert seen and set(seen) == {"VOICE"}
    assert judged[0]["interaction_mode"] == "VOICE"
    assert judged[0]["turn"]["answer"] == "EXPLAIN ANALYZE"
    text_session = start(engine)
    answer(engine, text_session.snapshot)
    assert judged[-1]["interaction_mode"] == "TEXT"
    legacy = first.snapshot.model_dump(mode="json")
    legacy["config"].pop("interaction_mode")
    assert Snapshot.model_validate(legacy).config.interaction_mode == "TEXT"


def test_new_attempt_reuses_profile_rubric_without_previous_evidence(setup, monkeypatch):
    provider, engine, _ = setup
    first = start(engine)
    after_target = answer(engine, first.snapshot)
    completed = answer(engine, after_target.snapshot) if not after_target.public.is_finished else after_target
    frozen = Blueprint(
        seniority=completed.snapshot.seniority,
        objectives=[state.objective for state in completed.snapshot.objectives.values()],
    )
    monkeypatch.setattr(provider, "blueprint", lambda _: pytest.fail("Frozen profile must not generate a new rubric"))
    assert "policy" not in StartRequest.model_fields
    second = engine.start(StartRequest(session_id="attempt-2", skills=[skill()], blueprint=frozen))
    assert second.snapshot.session_id == "attempt-2"
    assert second.snapshot.turns == []
    assert not second.public.is_finished
    assert second.public.pending_turn.turn_id != first.public.pending_turn.turn_id
    for key, state in second.snapshot.objectives.items():
        assert state.objective == first.snapshot.objectives[key].objective
        assert state.evidence_history == []
        assert state.assessment == Assessment.NOT_ASSESSED
    assert completed.public.is_finished


def test_reused_profile_blueprint_rejects_changed_requirements(setup):
    _, engine, _ = setup
    first = start(engine)
    frozen = Blueprint(
        seniority=first.snapshot.seniority,
        objectives=[state.objective for state in first.snapshot.objectives.values()],
    )
    with pytest.raises(ValueError, match="every requirement"):
        engine.start(StartRequest(session_id="other", skills=[skill("redis")], blueprint=frozen))


def test_matching_zero_gap_skill_is_verified_with_evidence(setup):
    _, engine, _ = setup
    initial = start(engine, max_questions=1)
    assert initial.public.pending_turn is not None
    result = answer(engine, initial.snapshot, "ok")
    assert result.public.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.AT
    assert result.public.report.objectives[0].evidence
    assert initial.snapshot.turns == []


def test_turn_cap_is_not_verification(setup):
    provider, engine, _ = setup
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    result = start(engine, max_questions_per_objective=3)
    for _ in range(3):
        result = answer(engine, result.snapshot, "unrelated")
    report = result.public.report
    assert report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert report.objectives[0].stop_reason == "LOCAL_BUDGET"
    assert all(e.observation == "NO_EVIDENCE" for e in report.objectives[0].evidence)


def test_passing_one_criterion_does_not_replace_full_coverage(setup):
    provider, engine, _ = setup
    provider.limit_criteria = True
    result = answer(engine, start(engine).snapshot)
    assert not result.public.is_finished
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert len(next(iter(result.snapshot.objectives.values())).criterion_results) == 1


def test_invalid_quote_and_generation_failure_leave_input_unchanged(setup):
    provider, engine, _ = setup
    provider.limit_criteria = True
    original = start(engine).snapshot
    saved = original.model_dump_json()
    provider.invalid_quote = True
    with pytest.raises(JudgmentUnavailableError) as failure:
        answer(engine, original)
    assert "excerpt" in str(failure.value.__cause__)
    provider.invalid_quote, provider.fail_question = False, True
    with pytest.raises(RuntimeError, match="outage"):
        answer(engine, original)
    assert original.model_dump_json() == saved


def test_snapshot_roundtrip_and_stale_turn(setup, monkeypatch):
    from pydantic import ValidationError
    provider, engine, _ = setup
    provider.criterion_count = 2
    original_question = provider.question
    seen_cv = []

    def question(context):
        seen_cv.append(json.loads(context)["cv_evidence"])
        return original_question(context)

    monkeypatch.setattr(provider, "question", question)
    task = "Optimize SQL queries"
    spans = ["Tối ưu truy vấn PostgreSQL trên dữ liệu bán hàng."]
    input_skill = skill(cv_evidence_spans=spans, priority=0.4, job_tasks=[
        {"description": task, "required_level": 3, "evidence_spans": [task]},
    ])
    initial = start(engine, [input_skill]).snapshot
    objective = initial.objectives[initial.pending_turn.objective_id].objective
    assert (objective.claim, objective.jd_evidence_spans) == (task, [task])
    expected_skills = [{
        "jd_skill_id": input_skill.jd_skill_id,
        "jd_skill_name": "",
        "matched_cv_skill_name": "",
        "semantic_alignment": "",
        "context_job": "",
        "cv_evidence_spans": spans,
        "importance_weight": input_skill.importance_weight,
    }]
    dumped_initial = initial.model_dump(mode="json")
    assert dumped_initial["skills"] == expected_skills
    assert {"required_proficiency", "inferred", "extension_criterion_ids", "rubric_version"}.isdisjoint(objective.model_dump())
    assert "started_at" not in dumped_initial

    for mutator in (
        lambda p: p.__setitem__("started_at", "2026-11-07T00:00:00Z"),
        lambda p: p.__setitem__("engine_version", "evidence-2.0"),
        lambda p: p["pending_turn"]["question"].__setitem__("assistance", "NONE"),
        lambda p: p["objectives"][initial.pending_turn.objective_id].update(clarification_spent=True),
    ):
        bad = initial.model_dump(mode="json")
        mutator(bad)
        with pytest.raises(ValidationError):
            Snapshot.model_validate(bad)

    restored = Snapshot.model_validate_json(initial.model_dump_json())
    assert restored == initial
    with pytest.raises(ValueError, match="Stale turn"):
        engine.respond(TransitionRequest(snapshot=restored, turn_id="wrong", expected_state_version=1, candidate_response="answer"))
    result = answer(engine, restored)
    assert result.public.state_version == 2
    assert result.snapshot.model_dump(mode="json")["skills"] == expected_skills
    assert seen_cv == [[], []]


def test_timeout_marks_unasked_objective_not_assessed(setup):
    _, engine, now = setup
    result = start(engine, [skill(), skill("java")])
    now[0] += timedelta(seconds=1000)
    result = answer(engine, result.snapshot)
    assert result.public.report.termination_reason == "TIME_BUDGET"
    assert all(obj.assessment == Assessment.NOT_ASSESSED for obj in result.public.report.objectives)


def test_durable_submission_keeps_remaining_time_through_queue_judging_and_generation(setup, monkeypatch):
    from adaptive_questioning.evidence.models import NextQuestionRequest
    provider, engine, clock = setup
    first = start(engine, [skill(), skill("java")]).snapshot
    received_at = first.deadline_at - timedelta(seconds=5)
    clock[0] = received_at + timedelta(minutes=2)
    original_judge, original_question = provider.judge, provider.question

    def slow_judge(context):
        clock[0] += timedelta(seconds=8)
        return original_judge(context)

    def slow_question(context):
        clock[0] += timedelta(minutes=2)
        return original_question(context)

    monkeypatch.setattr(provider, "judge", slow_judge)
    monkeypatch.setattr(provider, "question", slow_question)
    graded = engine.respond(TransitionRequest(
        snapshot=first,
        turn_id=first.pending_turn.turn_id,
        expected_state_version=first.state_version,
        candidate_response="EXPLAIN ANALYZE",
        received_at=received_at,
        defer_question=True,
    ))
    assert graded.public.awaiting_question and graded.public.paused_remaining_seconds == 5
    clock[0] += timedelta(minutes=4)
    restored = Snapshot.model_validate_json(graded.snapshot.model_dump_json())
    ready = engine.next_question(NextQuestionRequest(snapshot=restored, expected_state_version=restored.state_version))
    assert ready.public.pending_turn and ready.public.paused_remaining_seconds is None
    assert ready.public.deadline_at == clock[0] + timedelta(seconds=5)


def test_focused_mode_failure_and_budget_exclusions(setup):
    _, engine, _ = setup
    with pytest.raises(ValueError, match="phù hợp"):
        start(engine, mode="FOCUSED", focused_question_mode=Mode.CODING)
    result = start(engine, [skill(), skill("java")], max_questions=1)
    assert sum(s.lifecycle == "EXCLUDED" for s in result.snapshot.objectives.values()) == 1
    assert all(not objective.evidence for objective in result.public.report.objectives)


def test_reserves_a_follow_up_before_switching_to_another_skill(setup):
    provider, engine, _ = setup
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    initial = start(engine, [skill(), skill("java")], max_questions=2)
    first = initial.snapshot.pending_turn
    result = answer(engine, initial.snapshot)
    probe = result.snapshot.pending_turn
    assert probe.objective_id == first.objective_id
    assert probe.question.criterion_ids == first.question.criterion_ids
    active = next(o for o in result.public.report.objectives if o.objective_id == first.objective_id)
    assert active.criteria[0].follow_up_status == "AWAITING_ANSWER"
    finished = answer(engine, result.snapshot)
    assert finished.public.is_finished
    assert finished.public.report.turn_reviews[0].follow_up_status == "ANSWERED"
    other = next(o for o in finished.public.report.objectives if o.objective_id != first.objective_id)
    assert other.assessment == Assessment.NOT_ASSESSED


def test_question_limit_reports_no_follow_up_opportunity(setup):
    provider, engine, _ = setup
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    initial = start(engine, max_questions=1)
    finished = answer(engine, initial.snapshot)
    assert finished.public.is_finished
    assert finished.public.report.turn_reviews[0].follow_up_status == "NOT_ASKED"
    assert finished.public.report.objectives[0].criteria[0].follow_up_status == "NO_OPPORTUNITY"


def test_two_tasks_for_one_skill_keep_distinct_states(setup):
    _, engine, _ = setup
    tasks = [{"description": description, "required_level": 3, "evidence_spans": [description]}
             for description in ("Optimize queries", "Design schema")]
    result = start(engine, [skill(job_tasks=tasks)])
    assert len(result.snapshot.objectives) == 2
    assert len(set(result.snapshot.queue)) == 2


def test_api_projects_no_rubric_in_pending_turn(setup):
    _, engine, _ = setup
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    client = TestClient(app)
    response = client.post('/api/v2/interview/start', json=StartRequest(session_id="test", skills=[skill()]).model_dump(mode="json"))
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"snapshot", "public"}
    public = data["public"]
    assert not {"progress", "evidence_coverage", "target_attainment", "study_recommendations",
                "schema_version", "state_version", "is_finished"}.intersection(public["report"])
    for objective in public["report"]["objectives"]:
        assert not {"covered_criteria", "missing_criteria", "evidence_turn_ids", "inferred",
                    "lifecycle", "excluded_reason"}.intersection(objective)
        assert all("stop_reason" not in c and "turns_spent" not in c for c in objective["criteria"])
    assert not {"criteria", "skill_id", "answer", "feedback"}.intersection(public["pending_turn"])
    assert "belief" not in public


def test_below_target_and_diagnostic_recovery(setup):
    provider, engine, _ = setup
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    result = answer(engine, start(engine).snapshot)
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    assert result.snapshot.pending_turn.action == Action.EASIER
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot)
    assert result.public.report.objectives[0].assessment == Assessment.BELOW


def test_invalid_config_and_duplicate_skills(setup):
    _, engine, _ = setup
    with pytest.raises(ValueError):
        InterviewConfig(mode="FOCUSED")
    with pytest.raises(ValueError):
        InterviewConfig(mode="MIXED", focused_question_mode=Mode.DEBUGGING)
    with pytest.raises(ValueError, match="Duplicate"):
        start(engine, [skill(), skill()])


def test_easier_task_cannot_verify_target_competence(setup):
    provider, engine, _ = setup
    provider.inability = True
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    result = start(engine)
    result = answer(engine, result.snapshot, "I cannot solve this task")
    assert result.snapshot.pending_turn.action in {Action.SIMPLIFY, Action.EASIER}
    provider.inability = False
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    result = answer(engine, result.snapshot, "I can perform the simpler step")
    assert not next(iter(result.snapshot.objectives.values())).criterion_results
    assert result.public.report.objectives[0].assessment == Assessment.BELOW


def test_contradiction_requires_explicit_verification(setup):
    provider, engine, _ = setup
    provider.limit_criteria = True
    initial = start(engine).snapshot
    first = answer(engine, initial).snapshot
    previous_id = first.turns[0].question.criterion_ids[0]
    first.pending_turn.question.criterion_ids = [previous_id]
    first.pending_turn.variant_id = first.turns[0].variant_id
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    conflict = answer(engine, first).snapshot
    assert conflict.pending_turn.action == Action.VERIFY
    assert conflict.objectives[conflict.queue[0]].assessment == Assessment.INSUFFICIENT
    provider.resolve = True
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    resolved = answer(engine, conflict)
    state = next(iter(resolved.snapshot.objectives.values()))
    assert state.contradictions == []
    assert state.assessment == Assessment.INSUFFICIENT


def test_report_evidence_points_to_its_actual_turn(setup):
    _, engine, _ = setup
    initial = start(engine)
    turn_id = initial.public.pending_turn.turn_id
    result = answer(engine, initial.snapshot)
    objective = result.public.report.objectives[0]
    assert {e.turn_id for e in objective.evidence} == {turn_id}
    assert set(objective.evidence[0].model_dump()) == {
        "turn_id", "criterion_id", "response_excerpt", "performance", "rationale",
        "depth_role", "observation", "question_depth", "question_difficulty",
        "evidence_role", "variant_id", "independent",
    }


@pytest.mark.parametrize("observation,performance,text", [
    ("SUPPORTS", "AT_TARGET", "EXPLAIN ANALYZE"),
    ("CONTRADICTS", "BELOW", "Tôi sẽ xóa toàn bộ chỉ mục."),
    ("NO_EVIDENCE", "UNDETERMINED", "Em thích chơi cầu lông."),
    ("NO_EVIDENCE", "UNDETERMINED", "Em chưa biết."),
])
def test_turn_review_is_post_session_and_grounds_each_quote(setup, observation, performance, text):
    from adaptive_questioning.evidence.reporting import report
    provider, engine, _ = setup
    provider.criterion_count = 3
    provider.observation, provider.performance = observation, performance
    current = answer(engine, start(engine).snapshot, text)
    assert not current.public.is_finished
    for live in (current.public.report, report(current.snapshot)):
        assert not live.turn_reviews
        assert not any(o.study_recommendations or o.weaknesses or o.strengths for o in live.objectives)
        assert not any(e.rationale for o in live.objectives for e in o.evidence)
    finished = engine.stop(current.snapshot)
    review, = finished.public.report.turn_reviews
    assert review.turn_id == finished.public.turns[0].turn_id
    assert review.reason and review.next_step
    assert not review.excerpt or review.excerpt in text
    if observation in {"SUPPORTS", "CONTRADICTS"} or text == "Em chưa biết.":
        assert review.excerpt == text
    if text == "Em thích chơi cầu lông.":
        assert "Chưa có bằng chứng" in review.reason
    assert sum(c.assessment == Assessment.NOT_ASSESSED for c in finished.public.report.objectives[0].criteria) == 2


def test_stop_after_deadline_preserves_time_budget_reason(setup):
    _, engine, now = setup
    initial = start(engine)
    now[0] += timedelta(hours=1)
    assert engine.stop(initial.snapshot).public.report.termination_reason == "TIME_BUDGET"


def test_automatic_expiry_preserves_answer_and_clears_next_question_plan(setup, monkeypatch):
    provider, engine, now = setup
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    started = start(engine)
    attempt = engine.respond(TransitionRequest(
        snapshot=started.snapshot,
        turn_id=started.snapshot.pending_turn.turn_id,
        expected_state_version=started.snapshot.state_version,
        candidate_response="Quét toàn bảng luôn dùng chỉ mục.",
        defer_question=True,
    ))
    assert attempt.snapshot.next_question_plan is not None
    assert not attempt.public.is_finished

    def no_model_call(*args, **kwargs):
        pytest.fail("Expiry must not wait for a model call")

    monkeypatch.setattr("adaptive_questioning.evidence.routes.workflow", no_model_call)
    now[0] += timedelta(hours=1)
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).post("/api/v2/interview/expire", json=attempt.snapshot.model_dump(mode="json"))

    assert response.status_code == 200, response.text
    expired_snap = response.json()["snapshot"]
    assert "next_question_plan" not in expired_snap
    assert expired_snap["next_question_action"] is None
    expired = response.json()["public"]
    assert expired["is_finished"]
    assert expired["report"]["termination_reason"] == "TIME_BUDGET"
    assert expired["turns"] == attempt.public.model_dump(mode="json")["turns"]
    assert expired["report"]["objectives"][0]["criteria"][0]["assessment"] == Assessment.INSUFFICIENT


def test_blocked_hint_keeps_next_answer_independent(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    original = provider.judge

    def hint_once(context):
        judgment = original(context)
        judgment.feedback_contains_hint = True
        return judgment

    monkeypatch.setattr(provider, "judge", hint_once)
    initial = start(engine, max_questions=2).snapshot
    result = answer(engine, initial)
    assert all(item.observation == "UNCLEAR" and item.performance == "UNDETERMINED"
               for item in result.public.report.objectives[0].evidence)
    assert result.public.report.objectives[0].assessment == Assessment.INSUFFICIENT
    state = next(iter(result.snapshot.objectives.values()))
    provider.observation, provider.performance = "SUPPORTS", "AT_TARGET"
    second = answer(engine, result.snapshot)
    assert second.snapshot.objectives[state.objective.objective_id].evidence_history[-1].independent


@pytest.mark.parametrize("channel,code", [("TEXT", None), ("TEXT", "SELECT id FROM events"), ("VOICE", None)])
def test_checklist_recheck_uses_frozen_optional_criterion_and_records_answer(setup, monkeypatch, channel, code):
    provider, engine, _ = setup
    provider.criterion_count = 3
    first = start(engine)
    objective = next(iter(first.snapshot.objectives.values())).objective.model_copy(deep=True)
    criterion = objective.criteria[1]
    criterion.essential = False
    original_question = provider.question

    def question(context):
        draft = original_question(context)
        if provider.question_number > 2:
            draft.text = "Một tiến trình bị khóa khi cập nhật tồn kho. Bạn xác định giao dịch gây chờ thế nào?"
        draft.requires_code = code is not None
        return draft

    monkeypatch.setattr(provider, "question", question)
    request = StartRequest(
        session_id="recheck",
        skills=[skill()],
        blueprint=Blueprint(seniority=default_unknown_seniority(), objectives=[objective]),
        config={"interaction_mode": channel, "max_questions": 3, "duration_seconds": 300,
                "recheck": {"taskId": 1, "checklistItemId": 2}},
        prior_attempts={"mastered_skill_ids": [objective.skill_id]},
        recheck_target={"objective_id": objective.objective_id, "criterion_id": criterion.criterion_id,
                        "rubric_fingerprint": "same", "source_questions": [first.public.pending_turn.question]},
    )
    current = engine.start(request)
    assert provider.question_number == 2
    assert current.snapshot.pending_turn.question.criterion_ids == [criterion.criterion_id]
    assert current.public.pending_turn.requires_code == bool(code)
    assert current.public.pending_turn.question != first.public.pending_turn.question
    assert not current.public.report.turn_reviews
    result = engine.respond(TransitionRequest(
        snapshot=current.snapshot,
        expected_state_version=current.snapshot.state_version,
        turn_id=current.public.pending_turn.turn_id,
        candidate_response=code or "EXPLAIN ANALYZE",
    ))
    assert result.public.is_finished
    assert len(result.public.turns) == 1
    assert result.public.report.turn_reviews[0].excerpt == (code or "EXPLAIN ANALYZE")
    reports = result.public.report.objectives[0].criteria
    assert [c.assessment for c in reports] == [Assessment.NOT_ASSESSED, Assessment.AT, Assessment.NOT_ASSESSED]
    assert not reports[1].essential
    assert result.public.report.recheck_criterion == reports[1]
    assert result.public.report.coaching is None
    expired = current.snapshot.model_copy(deep=True)
    expired.deadline_at -= timedelta(minutes=6)
    assert engine.stop(expired).public.report.recheck_criterion.assessment == Assessment.INSUFFICIENT


@pytest.mark.parametrize("expires", [True, False])
def test_recheck_clarification_keeps_scope_until_time_or_question_budget(setup, expires):
    provider, engine, clock = setup
    provider.criterion_count = 3
    obj = next(iter(start(engine).snapshot.objectives.values())).objective
    selected = obj.criteria[1].criterion_id
    request = StartRequest(
        session_id="practice",
        skills=[skill()],
        blueprint=Blueprint(seniority=default_unknown_seniority(), objectives=[obj]),
        config={"max_questions": 3, "duration_seconds": 300, "recheck": {"taskId": 1, "checklistItemId": 2}},
        recheck_target={"objective_id": obj.objective_id, "criterion_id": selected, "rubric_fingerprint": "frozen"},
    )
    result = engine.start(request)
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    first_scope = result.snapshot.pending_turn.question.evidence_scope
    for n in range(3):
        turn = result.snapshot.pending_turn
        assert turn.question.criterion_ids == [selected]
        if n == 1:
            assert turn.action == Action.CLARIFY and turn.question.evidence_scope == first_scope
            if expires:
                clock[0] += timedelta(minutes=5)
        result = answer(engine, result.snapshot, "Lạc đề")
        if result.public.is_finished:
            break
    assert len(result.public.turns) == (1 if expires else 3)
    assert result.public.report.termination_reason == ("TIME_BUDGET" if expires else "QUESTION_BUDGET")
    assert result.public.report.recheck_criterion.assessment == Assessment.INSUFFICIENT


def test_two_question_draft_keeps_only_a_reviewed_complete_task(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    original_review = provider.review_question
    reviewed = []

    def draft(context):
        q = original(context)
        q.text = "Bạn sẽ phân tích sự cố này thế nào? Bạn sẽ viết thêm công cụ nào?"
        return q

    def review(context):
        reviewed.append(json.loads(context)["question"])
        return original_review(context)

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", review)
    result = start(engine)
    assert reviewed == [result.public.pending_turn.question]
    assert result.public.pending_turn.question == "Bạn sẽ phân tích sự cố này thế nào?"


def test_api_rejects_incompatible_schema_and_bad_config(setup):
    _, engine, _ = setup
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    with TestClient(app) as client:
        payload = StartRequest(session_id="test", skills=[skill()]).model_dump(mode="json")
        payload["config"]["mode"] = "FOCUSED"
        assert client.post('/api/v2/interview/start', json=payload).status_code == 422
        snapshot = start(engine).snapshot.model_dump(mode="json")
        snapshot["schema_version"] = 99
        assert client.post('/api/v2/interview/stop', json=snapshot).status_code == 422


@pytest.mark.parametrize("migrated", [False, True], ids=["legacy", "after-json-cleanup"])
def test_api_start_accepts_retired_blueprint_fields_and_rejects_unknown_fields(setup, monkeypatch, migrated):
    provider, engine, _ = setup
    initial = start(engine)
    legacy_blueprint = Blueprint(
        seniority=initial.snapshot.seniority,
        objectives=[state.objective for state in initial.snapshot.objectives.values()],
    ).model_dump(mode="json")
    for objective in legacy_blueprint["objectives"]:
        objective["rubric_fingerprint"] = "legacy-fingerprint"
        if not migrated:
            objective.update(
                required_proficiency=4.0,
                extension_criterion_ids=[],
                inferred=True,
                rubric_version="evidence-2.0",
            )
            for mode in objective["suitable_modes"]:
                mode["rationale"] = "Legacy rationale"

    monkeypatch.setattr(provider, "blueprint", lambda _: pytest.fail("Reused blueprint must not regenerate"))
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    with TestClient(app) as client:
        payload = StartRequest(session_id="attempt-legacy", skills=[skill()]).model_dump(mode="json")
        payload["blueprint"] = legacy_blueprint
        ok = client.post('/api/v2/interview/start', json=payload)
        assert ok.status_code == 200
        result = ok.json()
        assert result["snapshot"]["session_id"] == "attempt-legacy"
        assert result["public"]["pending_turn"] is not None
        for objective_id, state in initial.snapshot.objectives.items():
            assert result["snapshot"]["objectives"][objective_id]["objective"] == state.objective.model_dump(mode="json")

        bad_payload = StartRequest(session_id="attempt-bad", skills=[skill()]).model_dump(mode="json")
        bad_payload["blueprint"] = {
            **legacy_blueprint,
            "objectives": [{**legacy_blueprint["objectives"][0], "unexpected_field": "invalid"}],
        }
        assert client.post('/api/v2/interview/start', json=bad_payload).status_code == 422


@pytest.mark.parametrize("source_changed", [False, True])
def test_api_start_reuses_saved_task_paraphrase_only_with_same_jd_quotes(setup, monkeypatch, source_changed):
    provider, engine, _ = setup
    jd_quote = "Troubleshoot payment timeouts using request logs."
    interview_skill = skill("payments", job_tasks=[{
        "task_id": "saved-task", "evidence_spans": [jd_quote], "required_level": 3,
    }])
    blueprint = engine.build_blueprint(BlueprintRequest(skills=[interview_skill]))
    objective = blueprint.objectives[0]

    monkeypatch.setattr(provider, "blueprint", lambda _: pytest.fail("Reused blueprint must not regenerate"))
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    payload = StartRequest(
        session_id="saved-profile-attempt", skills=[interview_skill], blueprint=blueprint,
    ).model_dump(mode="json")
    if source_changed:
        payload["skills"][0]["job_tasks"][0]["evidence_spans"] = ["Investigate payment failures using traces."]

    with TestClient(app) as client:
        response = client.post("/api/v2/interview/start", json=payload)

    if source_changed:
        assert response.status_code == 422
        assert response.json()["detail"] == "Depth provenance must be grounded in the JD task"
    else:
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["public"]["pending_turn"]["objective_id"] == objective.objective_id
        assert result["snapshot"]["objectives"][objective.objective_id]["objective"] == objective.model_dump(mode="json")

def test_broad_round_reserves_unseen_core_skills_before_a_third_probe(setup):
    provider, engine, _ = setup
    provider.observation, provider.performance = "NO_EVIDENCE", "UNDETERMINED"
    result = start(engine, [skill(k) for k in ("java", "sql", "kafka", "testing", "docker")],
                   max_questions=6, duration_seconds=1500)
    for _ in range(6):
        if result.public.is_finished:
            break
        result = answer(engine, result.snapshot)
    ids = [t.objective_id for t in result.snapshot.turns]
    assert len(ids) == 6 and len(set(ids)) >= 4
    assert len(set(ids[:3])) >= 2


def test_explicit_production_is_not_inferred_from_hypothetical_question(setup):
    from adaptive_questioning.evidence.coverage_policy import requires_production
    _, engine, _ = setup
    result = start(engine, [skill("kafka")])
    state = next(iter(result.snapshot.objectives.values()))
    state.objective.jd_evidence_spans = ["Production experience with Apache Kafka for asynchronous events."]
    assert requires_production(state)
    state.objective.jd_evidence_spans = ["Familiarity with Kafka. Operate an application in production."]
    assert not requires_production(state)


def test_class_method_and_execution_are_independent_obligations(setup):
    from adaptive_questioning.evidence.requirements import fallback_requirements
    _, engine, _ = setup
    initial = start(engine)
    turn = initial.snapshot.pending_turn
    state = initial.snapshot.objectives[turn.objective_id]
    criterion = state.objective.criteria[0]
    variant = state.objective.variant(criterion.criterion_id, turn.variant_id)
    criterion.at_target = "Khai báo test class, test method và cách chạy với mã giả hoặc mã cụ thể."
    turn.question.text = "Hãy khai báo test class, test method và nêu cách chạy kiểm thử JUnit?"
    criterion.variants[criterion.variants.index(variant)] = variant.model_copy(update={"expected_evidence": criterion.at_target})
    assert len(fallback_requirements(turn, state)) == 3

def test_long_recheck_rejects_cosmetic_edits_but_accepts_a_new_decision():
    from adaptive_questioning.evidence.question_validation import repeats_source
    shared = "Bạn thiết kế API liệt kê các đơn hàng có phân trang, sắp xếp theo thời gian tạo. Hãy nêu route, phương thức HTTP, tham số và cấu trúc phản hồi "
    assert repeats_source(shared + "khi trang rỗng với 20 bản ghi.", shared + "nếu không có dữ liệu ở trang 30.")
    assert not repeats_source("Cần thay đổi gì để tránh mất bản ghi khi chèn đơn hàng trong lúc duyệt?", shared)
