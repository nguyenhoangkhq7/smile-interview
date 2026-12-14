"""Verify Practice vs Assessment mode, clarifying questions, behavioral STAR fallback, and coaching."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from adaptive_questioning.evidence.models import (
    Assessment,
    ConversationRequest,
    InterviewOpening,
    Mode,
    PriorAttemptContext,
    StartRequest,
)
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.routes import router
from test_evidence_workflow import answer, setup, skill, skill_with_task, start


def test_practice_mode_include_mastered_skills_rehearses_mastered_objectives(setup):
    _, engine, _ = setup
    prior = PriorAttemptContext(mastered_skill_ids={"postgresql"})
    assessment_res = engine.start(StartRequest(
        session_id="assess-mastered",
        skills=[skill("postgresql")],
        prior_attempts=prior,
        config={"session_purpose": "ASSESSMENT"},
    ))
    assert assessment_res.public.is_finished
    assert assessment_res.public.report.termination_reason == "ALL_COMPATIBLE_SKILLS_MASTERED"

    practice_res = engine.start(StartRequest(
        session_id="practice-mastered",
        skills=[skill("postgresql")],
        prior_attempts=prior,
        config={"session_purpose": "PRACTICE", "include_mastered_skills": True},
    ))
    assert not practice_res.public.is_finished
    assert practice_res.public.pending_turn is not None


def test_focused_behavioral_on_technical_jd_synthesizes_star_objectives(setup):
    _, engine, _ = setup
    res = engine.start(StartRequest(
        session_id="behavioral-fallback",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Java Intern"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 3},
    ))
    assert not res.public.is_finished
    assert res.snapshot.queue
    first_obj = res.snapshot.objectives[res.snapshot.queue[0]].objective
    assert first_obj.skill_id == "behavioral_competency"
    assert any(m.mode == Mode.BEHAVIORAL for m in first_obj.suitable_modes)


def test_mixed_mode_switches_turn_mode_to_cover_essential_criteria(setup, monkeypatch):
    monkeypatch.setattr("adaptive_questioning.evidence.workflow.available_coding_languages", lambda: [])
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)

    def two_mode_blueprint(context):
        entry = json.loads(context)["entries"][0]
        return [{
            "requirement_id": entry["requirement_id"],
            "target_depth": 2,
            "depth_rationale": "Vận dụng viết hàm và phân tích độ phức tạp.",
            "extension_depth": None,
            "source_excerpt": entry["description"],
            "criteria": [
                {
                    "below_target": "Sai logic",
                    "at_target": "Đúng logic",
                    "above_target": "Tối ưu O(n)",
                    "task_features": "Viết hàm xử lý mảng",
                    "essential": True,
                },
                {
                    "below_target": "Nêu sai độ phức tạp",
                    "at_target": "Nêu đúng O(n) và lý do",
                    "above_target": "Phân tích worst-case",
                    "task_features": "Giải thích độ phức tạp thời gian",
                    "essential": True,
                },
            ],
            "suitable_modes": [
                {"mode": "CODING", "criterion_indices": [0]},
                {"mode": "TECHNICAL_EXPLANATION", "criterion_indices": [1]},
            ],
            "estimated_seconds": 180,
        }]

    monkeypatch.setattr(provider, "blueprint", two_mode_blueprint)
    first = start(engine, [skill_with_task("python", "Write a function and explain its complexity")])
    assert first.public.pending_turn.mode == Mode.CODING
    second = answer(engine, first.snapshot, "def f(x): return x")
    assert not second.public.is_finished
    assert second.public.pending_turn.mode == Mode.TECHNICAL_EXPLANATION
    final = answer(engine, second.snapshot, "Độ phức tạp thời gian là O(n) vì duyệt tuyến tính một lần.")
    assert final.public.is_finished
    assert final.public.report.objectives[0].assessment == Assessment.AT


def test_clarify_endpoint_supports_practice_hints_and_does_not_consume_question_budget(setup):
    _, engine, _ = setup
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine

    started = engine.start(StartRequest(
        session_id="practice-clarify",
        skills=[skill("postgresql")],
        config={"session_purpose": "PRACTICE", "max_questions": 2},
    ))
    with TestClient(app) as client:
        c1 = client.post("/api/v2/interview/clarify", json={
            "snapshot": started.snapshot.model_dump(mode="json"),
            "turn_id": started.snapshot.pending_turn.turn_id,
            "expected_state_version": started.snapshot.state_version,
            "kind": "CLARIFY_PROMPT",
            "candidate_question": "Bảng dữ liệu có khoảng bao nhiêu dòng?",
        })
        assert c1.status_code == 200
        body1 = c1.json()
        assert len(body1["public"]["turns"]) == 0
        assert len(body1["public"]["pending_turn"]["clarifications"]) == 1
        assert body1["snapshot"]["state_version"] == started.snapshot.state_version + 1

        c2 = client.post("/api/v2/interview/clarify", json={
            "snapshot": body1["snapshot"],
            "turn_id": body1["public"]["pending_turn"]["turn_id"],
            "expected_state_version": body1["public"]["state_version"],
            "kind": "HINT",
            "candidate_question": "",
        })
        assert c2.status_code == 200
        body2 = c2.json()
        assert len(body2["public"]["pending_turn"]["clarifications"]) == 2

        c3 = client.post("/api/v2/interview/clarify", json={
            "snapshot": body2["snapshot"],
            "turn_id": body2["public"]["pending_turn"]["turn_id"],
            "expected_state_version": body2["public"]["state_version"],
            "kind": "CLARIFY_PROMPT",
            "candidate_question": "Hỏi thêm nữa?",
        })
        assert c3.status_code == 422

    assess_started = engine.start(StartRequest(
        session_id="assess-no-hint",
        skills=[skill("postgresql")],
        config={"session_purpose": "ASSESSMENT"},
    ))
    with TestClient(app) as client:
        denied = client.post("/api/v2/interview/clarify", json={
            "snapshot": assess_started.snapshot.model_dump(mode="json"),
            "turn_id": assess_started.snapshot.pending_turn.turn_id,
            "expected_state_version": assess_started.snapshot.state_version,
            "kind": "HINT",
            "candidate_question": "",
        })
        assert denied.status_code == 422


def test_post_interview_report_includes_reference_answer_and_intro_feedback_without_internal_maps(setup):
    provider, engine, _ = setup
    started = engine.start(StartRequest(
        session_id="behavioral-coaching",
        skills=[skill("postgresql")],
        opening=InterviewOpening(role_title="Backend Engineer"),
        config={"focused_question_mode": Mode.BEHAVIORAL, "max_questions": 1},
    ))
    intro_done = engine.converse(ConversationRequest(
        snapshot=started.snapshot,
        message_id=started.snapshot.conversation.message.message_id,
        expected_state_version=started.snapshot.state_version,
        action="SUBMIT_INTRODUCTION",
        introduction="Em là sinh viên năm 4 CNTT, từng làm dự án web với PostgreSQL và Spring Boot trong 1 năm.",
    ))
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    finished = answer(engine, intro_done.snapshot, "Nhóm em có lần bị trễ tiến độ nên mọi người cố gắng làm thêm.")
    assert finished.public.is_finished
    report = finished.public.report
    assert report.coaching is not None
    assert report.coaching.introduction_feedback
    # PublicSessionCoaching strips redundant per-turn maps already projected into turn_reviews.
    assert "turn_reference_answers" not in report.coaching.model_dump()
    assert len(report.turn_reviews) == 1
    assert report.turn_reviews[0].reference_answer


def test_prior_criteria_skip_mastered_and_optionally_skip_unmet_criteria(setup, monkeypatch):
    monkeypatch.setattr("adaptive_questioning.evidence.workflow.available_coding_languages", lambda: [])
    provider, engine, _ = setup
    engine.policy = InterviewPolicy(allow_extension_probes=False)

    def three_criteria_blueprint(context):
        entry = json.loads(context)["entries"][0]
        return [{
            "requirement_id": entry["requirement_id"],
            "target_depth": 2,
            "depth_rationale": "Vận dụng xử lý ngoại lệ và quản lý bộ nhớ.",
            "extension_depth": None,
            "source_excerpt": entry["description"],
            "criteria": [
                {
                    "below_target": "Nhầm lẫn loại ngoại lệ",
                    "at_target": "Trình bày đúng cách xử lý ngoại lệ",
                    "above_target": "Thiết kế hierarchy ngoại lệ sạch",
                    "task_features": "Xử lý ngoại lệ Java",
                    "essential": True,
                },
                {
                    "below_target": "Chọn sai cấu trúc",
                    "at_target": "Chọn đúng Map/Set theo bài toán",
                    "above_target": "Phân tích va chạm hash",
                    "task_features": "Sử dụng Collections",
                    "essential": True,
                },
                {
                    "below_target": "Hiểu sai vòng đời đối tượng",
                    "at_target": "Giải thích đúng heap và tham chiếu",
                    "above_target": "Tối ưu cấu hình GC",
                    "task_features": "Quản lý bộ nhớ và GC",
                    "essential": True,
                },
            ],
            "suitable_modes": [
                {"mode": "CODING", "criterion_indices": [0]},
                {"mode": "TECHNICAL_EXPLANATION", "criterion_indices": [1, 2]},
            ],
            "estimated_seconds": 180,
        }]

    monkeypatch.setattr(provider, "blueprint", three_criteria_blueprint)
    task_text = "Viết hàm xử lý ngoại lệ Java và giải thích quản lý bộ nhớ"
    baseline = start(engine, [skill_with_task("java", task_text)])
    obj = next(iter(baseline.snapshot.objectives.values())).objective
    c1, c2, c3 = [c.criterion_id for c in obj.criteria]

    prior_mixed = PriorAttemptContext(
        objective_assessments={obj.objective_id: "DEMONSTRATED_BELOW_TARGET"},
        criterion_assessments={
            c1: "DEMONSTRATED_BELOW_TARGET",
            c2: "DEMONSTRATED_AT_TARGET",
        },
    )
    skip_unmet = engine.start(StartRequest(
        session_id="java-skip-unmet",
        skills=[skill_with_task("java", task_text)],
        prior_attempts=prior_mixed,
        config={"session_purpose": "ASSESSMENT", "include_unmet_criteria": False, "max_questions": 5},
    ))
    assert not skip_unmet.public.is_finished
    assert skip_unmet.snapshot.pending_turn.question.criterion_ids == [c3]
    assert skip_unmet.snapshot.pending_turn.mode == Mode.TECHNICAL_EXPLANATION
    done_skip = answer(engine, skip_unmet.snapshot, "Heap lưu object, GC thu gom các object không còn tham chiếu.")
    assert done_skip.public.is_finished
    assert done_skip.snapshot.objectives[obj.objective_id].stop_reason == "SUFFICIENT_EVIDENCE"

    include_unmet = engine.start(StartRequest(
        session_id="java-include-unmet",
        skills=[skill_with_task("java", task_text)],
        prior_attempts=prior_mixed,
        config={"session_purpose": "ASSESSMENT", "include_unmet_criteria": True, "max_questions": 5},
    ))
    assert include_unmet.snapshot.pending_turn.question.criterion_ids == [c1]
    assert include_unmet.snapshot.pending_turn.mode == Mode.CODING
    after_c1 = answer(engine, include_unmet.snapshot, "Checked exception cần khai báo hoặc catch rõ ràng.")
    assert not after_c1.public.is_finished
    assert after_c1.snapshot.pending_turn.question.criterion_ids == [c3]
    assert after_c1.snapshot.pending_turn.mode == Mode.TECHNICAL_EXPLANATION
    after_c3 = answer(engine, after_c1.snapshot, "Heap lưu object, GC thu gom các object không còn tham chiếu.")
    assert after_c3.public.is_finished
    assert c2 not in [cid for turn in after_c3.snapshot.turns for cid in turn.question.criterion_ids]

    prior_only_unmet = PriorAttemptContext(
        objective_assessments={obj.objective_id: "DEMONSTRATED_BELOW_TARGET"},
        criterion_assessments={
            c1: "DEMONSTRATED_BELOW_TARGET",
            c2: "DEMONSTRATED_AT_TARGET",
            c3: "DEMONSTRATED_AT_TARGET",
        },
    )
    with pytest.raises(ValueError, match="tiêu chí chưa đạt"):
        engine.start(StartRequest(
            session_id="java-only-unmet-blocked",
            skills=[skill_with_task("java", task_text)],
            prior_attempts=prior_only_unmet,
            config={"session_purpose": "ASSESSMENT", "include_unmet_criteria": False},
        ))
    only_c1 = engine.start(StartRequest(
        session_id="java-only-unmet-allowed",
        skills=[skill_with_task("java", task_text)],
        prior_attempts=prior_only_unmet,
        config={"session_purpose": "ASSESSMENT", "include_unmet_criteria": True},
    ))
    assert only_c1.snapshot.pending_turn.question.criterion_ids == [c1]
    finished_c1 = answer(engine, only_c1.snapshot, "Checked exception cần khai báo hoặc catch rõ ràng.")
    assert finished_c1.public.is_finished
    assert len(finished_c1.snapshot.turns) == 1
