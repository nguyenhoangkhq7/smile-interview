"""Recoverable generation failures, validation contracts, and single-call review checks."""
import json

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.assessment import validate_judgment
from adaptive_questioning.evidence.dspy_modules import build_judge_inputs
from adaptive_questioning.evidence.models import (
    Action,
    ConversationRequest,
    InterviewOpening,
    NextQuestionRequest,
    Question,
    StartRequest,
    Turn,
)
from adaptive_questioning.evidence.provider import CalibratedReview, DSPyAssessmentProvider
from adaptive_questioning.evidence.question_validation import (
    VOICE_MAX_WORDS,
    include_previous_diagnostic_code,
    question_errors,
    single_question,
)
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR
from test_calibrated_interview import _reading
from test_evidence_workflow import answer, setup, skill, skill_with_task, start

_MISSING_SNIPPET = (
    "Đoạn mã sau tìm chỉ số của phần tử dương đầu tiên trong danh sách. "
    "Hãy chỉ ra dòng hoặc logic sai và đưa ra một ví dụ đầu vào cụ thể khiến hàm trả về kết quả sai."
)
_WITH_SNIPPET = (
    "Đoạn mã sau tìm chỉ số của phần tử dương đầu tiên, hoặc trả -1 nếu không có.\n\n"
    "```python\n"
    "def first_positive_index(values):\n"
    "    for i, value in enumerate(values):\n"
    "        if value >= 0:\n"
    "            return i\n"
    "    return -1\n"
    "```\n\n"
    "Đầu vào nào khiến hàm trả sai chỉ số?"
)


def _contract(mode="TECHNICAL_EXPLANATION", depth=2, difficulty=2, **extra):
    return {
        "mode": mode,
        "depth": depth,
        "difficulty": difficulty,
        "evidence_role": "TARGET",
        "variant_id": "target",
        "criterion_ids": ["c1"],
        **extra,
    }


def test_calibrated_question_binds_server_metadata_and_reviews_blindly():
    lm = dspy.utils.DummyLM([
        {"question": {"text": "Trong module xử lý đơn, bạn đặt ranh giới giao dịch ở đâu?", "evidence_scope": "other-scope"}},
        {"review": _reading(2, 2, safety_verdict="WRONG_SKILL", reason="Sai kỹ năng cần đánh giá.").model_dump()},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))
    contract = _contract(mode="DESIGN", depth=2, difficulty=2, evidence_scope="cart")
    question = provider.question(json.dumps({
        "action": "CLARIFY",
        "validation_error": "WRONG_SKILL",
        "required_question_contract": contract,
    }))
    assert (question.mode, question.depth, question.difficulty, question.criterion_ids) == ("DESIGN", 2, 2, ["c1"])
    assert provider.review_question(json.dumps({
        "question": question.text, "variant_contract": contract,
    })).verdict == "WRONG_SKILL"


def test_judge_inputs_expose_numbered_passages_for_single_paragraph():
    reply = "Tôi viết các kịch bản. Đồng nghiệp tổ chức thư mục."
    context = {
        "turn": {"answer": reply},
        "answer_lines": [{"line": 1, "text": reply}],
        "validation_error": "Evidence excerpt not found in candidate answer",
    }
    inputs = build_judge_inputs(json.dumps(context))
    cand = json.loads(inputs["candidate_answer"])
    assert cand["answer_passages"]["1"] == "Tôi viết các kịch bản."
    assert cand["answer_passages"]["2"] == "Đồng nghiệp tổ chức thư mục."


@pytest.mark.parametrize("last_line,expected", [(1, "Tôi dùng Kafka cho mọi pipeline."), (9, None)])
def test_indexed_reassessment_resolves_only_original_lines(last_line, expected):
    reply = "Tôi dùng Kafka cho mọi pipeline."
    observation = {
        "criterion_id": "c1",
        "observation": "CONTRADICTS",
        "performance": "BELOW",
        "rationale": "Ứng viên chọn một công cụ cho mọi yêu cầu.",
        "response_excerpt": "trích sai",
        "response_line_range": [1, last_line],
    }
    lm = dspy.utils.DummyLM([{"reasoning": "Nhận định.", "assessment": {"observations": [observation], "feedback": ""}}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    turn = Turn.model_construct(answer=reply, submitted_code=None, question=Question.model_construct(criterion_ids=["c1"]))
    context = {"turn": {"answer": reply}, "answer_lines": [{"line": 1, "text": reply}]}
    judgment = provider.judge(json.dumps(context))
    if expected:
        validate_judgment(judgment, turn)
        assert judgment.observations[0].response_excerpt == expected
    else:
        with pytest.raises(ValueError, match="Evidence excerpt not found"):
            validate_judgment(judgment, turn)


def test_passage_id_resolves_verbatim_substring_in_single_pass():
    reply = "Đồng nghiệp chọn Spark. Tôi dùng Kafka cho mọi pipeline."
    obs = {
        "criterion_id": "c1",
        "observation": "CONTRADICTS",
        "performance": "BELOW",
        "rationale": "Ứng viên áp dụng Kafka cho mọi tình huống.",
        "passage_id": 2,
    }
    lm = dspy.utils.DummyLM([{"reasoning": "Nhận định.", "assessment": {"observations": [obs], "feedback": ""}}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    turn = Turn.model_construct(answer=reply, submitted_code=None, question=Question.model_construct(criterion_ids=["c1"]))
    context = {"turn": {"answer": reply}, "answer_lines": [{"line": 1, "text": reply}]}
    judgment = provider.judge(json.dumps(context))
    assert len(lm.history) == 1
    validate_judgment(judgment, turn)
    assert judgment.observations[0].response_excerpt == "Tôi dùng Kafka cho mọi pipeline."


def test_length_of_review_explanation_cannot_change_its_verdict():
    verdict = CalibratedReview(
        verdict="WRONG_SKILL",
        observed_depth=2,
        observed_difficulty=2,
        depth_evidence="Đúng mức độ.",
        difficulty_evidence="Đúng độ phức tạp.",
        reason="Lệch tiêu chí. " * 30,
    )
    assert verdict.verdict == "WRONG_SKILL" and len(verdict.reason) == 300


def test_initial_review_receives_cv_without_leaking_target_axes():
    lm = dspy.utils.DummyLM([{"review": _reading(2, 2, safety_verdict="UNANSWERABLE", reason="Thiếu quy tắc.").model_dump()}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=None)
    result = provider.review_question(json.dumps({
        "action": "INITIAL",
        "question": "Đơn hàng thiếu địa chỉ. Server bắt buộc phải từ chối hay vẫn lưu?",
        "cv_evidence": ["Em xây API bằng Java."],
        "variant_contract": {"depth": 2, "difficulty": 2, "variant_id": "target"},
    }, ensure_ascii=False))
    assert result.verdict == "UNANSWERABLE"
    prompt = json.dumps(lm.history[0]["messages"], ensure_ascii=False)
    assert "Em xây API bằng Java." in prompt
    assert "variant_id" not in prompt


@pytest.mark.parametrize("text,requires_code,is_valid", [
    ("Trong Python, bạn viết một dòng lệnh để tính tổng số phút như thế nào?", False, False),
    ("Giá trị số dùng để làm gì trong một phép tính tổng?", True, False),
    ("Giải thích biến tích lũy dùng để làm gì khi tính tổng các số.", False, True),
])
def test_foundation_probe_checks_the_requested_work(text, requires_code, is_valid):
    contract = _contract(mode="CODING", depth=1, difficulty=2, evidence_role="DIAGNOSTIC", variant_id="easier_l1")
    question = Question(text=text, evidence_scope="prior-step", requires_code=requires_code, **contract)
    context = {"action": Action.EASIER, "interaction_mode": "TEXT", "required_question_contract": contract}
    errors = question_errors(question, context)
    assert (not errors) == is_valid


@pytest.mark.parametrize("text,previous,valid", [
    ("Nếu dùng `LEFT JOIN`, khách hàng chưa có đơn sẽ xuất hiện ra sao?",
     "Hãy viết truy vấn đếm đơn cho mọi khách hàng.", False),
    ("Nếu dùng `LEFT JOIN`, khách hàng chưa có đơn sẽ xuất hiện ra sao?",
     "Hãy viết truy vấn dùng LEFT JOIN để đếm đơn cho mọi khách hàng.", True),
    ("Nếu chạy `d['A'] = d.get('A', 0) + 5`, d sẽ thay đổi thế nào?",
     "Hãy viết hàm Python tính tổng theo từng mã.", False),
    ("Với `d = {}`, một dict có thể dùng mã nhân viên làm khóa để làm gì?",
     "Hãy viết hàm Python tính tổng theo từng mã.", True),
])
def test_foundation_coding_probe_does_not_introduce_worked_solution(text, previous, valid):
    contract = _contract(mode="CODING", depth=1, difficulty=2, evidence_role="DIAGNOSTIC", variant_id="easier_l1")
    question = Question(text=text, evidence_scope="prerequisite", **contract)
    context = {
        "action": Action.EASIER,
        "required_question_contract": contract,
        "interaction_mode": "TEXT",
        "history": [{"question": previous, "answer": "Em chưa làm được."}],
    }
    assert (not question_errors(question, context)) == valid


@pytest.mark.parametrize("action", [Action.INITIAL, Action.CLARIFY])
@pytest.mark.parametrize("text,valid", [
    ("Bạn lưu bản nháp ở đâu và gắn nó với cái gì để mở lại trên máy khác?", False),
    ("JD yêu cầu đánh đổi khi lưu nháp. Bạn lưu nháp ở đâu và gắn với cái gì?", False),
    ("Máy thứ hai đăng nhập lại. Bạn sẽ lấy đúng bản nháp của người dùng bằng cách nào?", True),
])
def test_l4_question_requires_a_design_mechanism(text, valid, action):
    contract = _contract(mode="DESIGN", depth=4, difficulty=2)
    question = Question(text=text, evidence_scope="draft-sync", **contract)
    context = {"action": action, "required_question_contract": contract, "interaction_mode": "TEXT"}
    assert (not question_errors(question, context)) == valid


@pytest.mark.parametrize("text,valid", [
    ("Với trường số lượng từ 1 đến 10, em sẽ chọn những giá trị cụ thể nào để kiểm thử?", False),
    ("Chỉ xét phía ngoài giới hạn trên 10. Giá trị nguyên gần giới hạn đó nhất là bao nhiêu?", True),
])
def test_clarification_rejects_near_duplicate_but_accepts_a_narrower_probe(text, valid):
    contract = _contract(mode="TECHNICAL_EXPLANATION", depth=2, difficulty=2, evidence_scope="cart")
    question = Question(text=text, **contract)
    context = {
        "action": Action.CLARIFY,
        "required_question_contract": contract,
        "interaction_mode": "TEXT",
        "history": [{
            "question": "Số lượng hợp lệ từ 1 đến 10. Với trường số lượng này, em sẽ chọn những giá trị nào để kiểm thử?",
        }],
    }
    assert (not question_errors(question, context)) == valid


def test_debugging_clarification_reuses_published_code(setup, monkeypatch):
    provider, engine, _ = setup
    code = "```js\nload(id).then(setItems);\n```"
    original = provider.question

    def draft(context):
        question = original(context)
        if json.loads(context)["action"] == "INITIAL":
            question.text = f"{code}\n\nVì sao dữ liệu hiển thị có thể lệch mục đang được chọn?"
        else:
            question.text = "Khi bỏ chọn một mục, thao tác nào trong đoạn mã ở trên vẫn có thể cập nhật danh sách và vì sao?"
        return question

    monkeypatch.setattr(provider, "question", draft)
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    first = start(engine, [skill_with_task("javascript", "Chẩn đoán bộ lọc hiển thị sai")]).snapshot
    second = answer(engine, first, "Em thấy thứ tự có vấn đề.").snapshot
    assert second.pending_turn.action == Action.CLARIFY
    assert second.pending_turn.question.text.startswith(code)
    assert second.pending_turn.question.evidence_scope == first.pending_turn.question.evidence_scope


def test_diagnostic_cannot_substitute_previous_code_for_an_unshown_new_snippet():
    contract = _contract(mode="DEBUGGING", depth=2, difficulty=2)
    question = Question(text="Đoạn mã sau đây thay đổi kết quả thế nào?", evidence_scope="existing", **contract)
    context = {
        "action": Action.CLARIFY,
        "interaction_mode": "TEXT",
        "history": [{"question": "```js\nload(id).then(setItems);\n```"}],
    }
    assert include_previous_diagnostic_code(question, context) is question


@pytest.mark.parametrize("text", [
    "Đầu vào:\n1. Nếu chuỗi rỗng, trả về False.\n2. Nếu hợp lệ, trả về True.\nBạn sẽ viết prompt ra sao?",
    'Với URL https://a.example/?x=1 và https://b.example/?x=2, bạn sẽ kiểm thử ra sao?',
    '''Với chuỗi "a?b@example.com" và 'c?d@example.com', bạn kiểm thử hàm ra sao?''',
])
def test_data_question_marks_and_conditional_constraints_are_not_extra_tasks(text):
    assert single_question(text)


@pytest.mark.parametrize("text", [
    "Bạn viết prompt gì? Bạn sẽ review mã ra sao?",
    "1. Hãy viết prompt.\n2. Sau khi AI trả lời, hãy review mã.",
    "1. Viết prompt.\n2. Nếu mã sai, hãy mô tả cách sửa lỗi.",
    "Em hãy phân tích nguyên nhân chính gây chậm và đề xuất một câu lệnh SQL cụ thể để tối ưu truy vấn.",
])
def test_independent_response_tasks_are_still_rejected(text):
    assert not single_question(text)


@pytest.mark.parametrize(("text", "mode", "missing"), [
    (_MISSING_SNIPPET, "TEXT", True),
    (_MISSING_SNIPPET, "VOICE", True),
    ("Đoạn mã `first_positive_index(values)` dưới đây sai ở đâu?", "TEXT", True),
    ("Đoạn mã C# bên dưới trả về giá trị sai. Đầu vào nào cho thấy lỗi?", "TEXT", True),
    ("The following code returns the wrong index. Which input demonstrates the bug?", "TEXT", True),
    (_MISSING_SNIPPET + "\n\n```python\n# TODO\n...\n```", "TEXT", True),
    (_WITH_SNIPPET, "TEXT", False),
    ("Đoạn mã sau trả về giá trị sai: `return len(values) - 1`. Đầu vào nào cho thấy lỗi?", "TEXT", False),
    ("Hàm trả vị trí đầu tiên có giá trị lớn hơn hoặc bằng 0. Đầu vào nào cho thấy hàm bỏ sót yêu cầu chỉ tìm số dương?",
     "VOICE", False),
    ("Bạn sẽ kiểm thử đoạn mã sau khi đồng đội sửa lỗi bằng cách nào?", "TEXT", False),
])
def test_referenced_code_requires_actual_snippet(text, mode, missing):
    contract = _contract(mode="DEBUGGING", depth=2, difficulty=2)
    question = Question(text=text, evidence_scope="first-positive", **contract)
    errors = question_errors(question, {"required_question_contract": contract, "interaction_mode": mode})
    if missing:
        assert any("missing code snippet" in error for error in errors)
    else:
        assert not errors


def test_next_question_repairs_missing_code_before_delivery(setup, monkeypatch):
    provider, engine, _ = setup
    generate = provider.question
    base_review = provider.review_question
    calls, reviewed = [], []

    def draft(context):
        calls.append(json.loads(context))
        result = generate(context)
        result.text = _MISSING_SNIPPET if len(calls) == 1 else _WITH_SNIPPET
        return result

    def review(context):
        reviewed.append(json.loads(context)["question"])
        return base_review(context)

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", review)
    first = engine.start(StartRequest(session_id="test", skills=[skill("ai_tools_usage")], opening=InterviewOpening()))
    queued = engine.converse(ConversationRequest(
        snapshot=first.snapshot, expected_state_version=first.snapshot.state_version,
        message_id=first.snapshot.conversation.message.message_id, action="SKIP_INTRODUCTION", defer_question=True,
    ))
    result = engine.next_question(NextQuestionRequest(snapshot=queued.snapshot, expected_state_version=queued.snapshot.state_version))
    assert result.public.pending_turn.question == _WITH_SNIPPET
    assert reviewed == [_WITH_SNIPPET]
    assert "missing code snippet" in calls[1]["validation_error"]
    assert calls[0]["required_question_contract"] == calls[1]["required_question_contract"]


@pytest.mark.parametrize("word_count, rejected", [(VOICE_MAX_WORDS, False), (VOICE_MAX_WORDS + 1, True)])
def test_voice_length_boundary(word_count, rejected):
    contract = _contract(mode="DEBUGGING", depth=3, difficulty=2)
    question = Question(text=" ".join(["API"] * (word_count - 1) + ["chậm?"]), evidence_scope="slow-api", **contract)
    context = {"required_question_contract": contract, "interaction_mode": "VOICE"}
    errors = question_errors(question, context)
    assert bool(errors) == rejected


def test_long_voice_question_is_rewritten_with_same_target_and_depth(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    calls = []
    concise = "API phản hồi chậm nhưng CPU vẫn bình thường. Bạn sẽ kiểm tra gì đầu tiên?"

    def question(context):
        calls.append(json.loads(context))
        result = original(context)
        result.evidence_scope = "slow-api"
        result.text = ("Bối cảnh hệ thống đang phục vụ nhiều người dùng. " * 12 + concise
                       if len(calls) == 1 else concise)
        return result

    monkeypatch.setattr(provider, "question", question)
    result = start(engine, interaction_mode="VOICE")
    turn = result.snapshot.pending_turn
    pending = turn.question
    assert len(calls) == 2
    assert "VOICE question must use at most" in calls[1]["validation_error"]
    assert calls[0]["required_question_contract"] == calls[1]["required_question_contract"]
    assert pending.text == concise
    assert turn.question_depth == calls[0]["required_question_contract"]["depth"]
    assert pending.evidence_scope == "slow-api"


def test_text_problem_data_is_not_subject_to_voice_limit(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    text = "Log hệ thống:\n```\n" + "request duration=5000ms\n" * 100 + "```\nBạn chẩn đoán nguyên nhân nào?"

    def question(context):
        result = original(context)
        result.text = text
        return result

    monkeypatch.setattr(provider, "question", question)
    result = start(engine, interaction_mode="TEXT")
    assert result.snapshot.pending_turn.question.text == text


def test_retry_identifies_the_exact_invalid_field_and_keeps_the_contract(setup, monkeypatch, caplog):
    provider, engine, _ = setup
    original = provider.question
    calls = []

    def question(context):
        calls.append(json.loads(context))
        result = original(context)
        if len(calls) == 1:
            result.depth = 4
        return result

    monkeypatch.setattr(provider, "question", question)
    result = start(engine)
    assert result.public.pending_turn
    assert len(calls) == 2
    assert "depth must equal" in calls[1]["validation_error"]
    assert "criterion_ids" not in calls[1]["validation_error"]
    assert calls[1]["required_question_contract"] == calls[0]["required_question_contract"]
    assert "depth must equal" in caplog.text
    assert result.public.pending_turn.question not in caplog.text


def test_deferred_answer_is_graded_once_and_next_question_falls_back_safely(setup, monkeypatch):
    provider, engine, _ = setup
    provider.criterion_count = 2
    initial = start(engine).snapshot
    generate, judge = provider.question, provider.judge
    drafts, judgments = [], []

    def invalid(context):
        drafts.append(context)
        question = generate(context)
        question.evidence_scope = ""
        return question

    def count_judgment(context):
        judgments.append(context)
        return judge(context)

    monkeypatch.setattr(provider, "question", invalid)
    monkeypatch.setattr(provider, "judge", count_judgment)
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    with TestClient(app) as client:
        submitted = client.post('/api/v2/interview/respond', json={
            "snapshot": initial.model_dump(mode="json"),
            "turn_id": initial.pending_turn.turn_id,
            "expected_state_version": initial.state_version,
            "candidate_response": "EXPLAIN ANALYZE",
            "defer_question": True,
        })
        assert submitted.status_code == 200
        saved = submitted.json()
        assert saved["public"]["awaiting_question"] and saved["public"]["pending_turn"] is None
        assert saved["public"]["turns"][0]["answer"] == "EXPLAIN ANALYZE"
        assert len(judgments) == 1 and not drafts

        # The reviewer can calibrate the replacement without grading the answer again.
        generation = {"snapshot": saved["snapshot"], "expected_state_version": saved["public"]["state_version"]}
        delivered = client.post('/api/v2/interview/next-question', json=generation)
        assert delivered.status_code == 200
        pending = delivered.json()["snapshot"]["pending_turn"]
        assert not pending.get("local_reserve")
        assert pending["observed_difficulty"] == pending["question_difficulty"]
        assert pending["evidence_requirements"]
        assert len(judgments) == 1 and len(drafts) == 2
