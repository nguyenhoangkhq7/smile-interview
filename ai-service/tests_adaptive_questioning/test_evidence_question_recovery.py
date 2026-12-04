"""Recoverable generation failures and precise repair feedback, without weakened contracts."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.question_validation import (
    neutral_assessment_wording,
    VOICE_MAX_WORDS, include_previous_diagnostic_code, question_errors, scoped_async_filter_opening,
    scoped_diagnostic_question, single_question,
)
from adaptive_questioning.evidence.models import ConversationRequest, InterviewOpening, NextQuestionRequest, Question, StartRequest
from adaptive_questioning.evidence.errors import QuestionUnavailableError
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
import dspy
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR
from test_evidence_workflow import setup, skill, start, answer


def test_assessment_probe_does_not_supply_the_mechanism_it_asks_for():
    probe = Question(text="Khi hai yêu cầu cùng key đến đồng thời, máy chủ dựa vào cơ chế nào "
                     "— ví dụ một unique constraint chặn lần chèn thứ hai, hay khóa trong transaction? "
                     "Không cần viết code.", mode="TECHNICAL_EXPLANATION", criterion_ids=["criterion"])
    revised = neutral_assessment_wording(probe, "CLARIFY", [])
    assert revised.text.endswith("máy chủ dựa vào cơ chế nào? Không cần viết code.")
    assert revised.criterion_ids == probe.criterion_ids
    assert neutral_assessment_wording(probe, "ASK_INITIAL", []) is probe


@pytest.mark.parametrize("lead", ["có ghi sẽ có", "có yêu cầu làm"])
def test_assessment_preserves_an_optional_sql_exercise_in_the_jd(lead):
    draft = Question(text=f"JD của vị trí {lead} bài SQL trên dữ liệu đơn hàng. Hãy viết truy vấn.",
                     mode="CODING", criterion_ids=["sql"])
    corrected = neutral_assessment_wording(draft, "ASK_INITIAL", ["Có thể có bài SQL trên dữ liệu đơn hàng."])
    assert corrected.text == "Theo JD, có thể có bài SQL trên dữ liệu đơn hàng. Hãy viết truy vấn."
    assert neutral_assessment_wording(draft, "ASK_INITIAL", ["Sẽ có bài SQL."]) is draft
    assert neutral_assessment_wording(draft, "ASK_INITIAL", ["Có thể có bài SQL.", "Phải làm bài SQL."]) is draft


_MISSING_SNIPPET = (
    "Đoạn mã sau tìm chỉ số của phần tử dương đầu tiên trong danh sách. "
    "Hãy chỉ ra dòng hoặc logic sai và đưa ra một ví dụ đầu vào cụ thể khiến hàm trả về kết quả sai."
)


def test_rewrite_preserves_contract_and_reviewer_checks_repaired_task():
    lm = dspy.utils.DummyLM([
        {"text": "Trong module xử lý đơn, bạn đặt ranh giới giao dịch ở đâu?",
         "evidence_scope": "other-scope", "coding_spec": None, "requires_code": False},
        {"review": {"verdict": "WRONG_SKILL", "reason": "Sai kỹ năng cần đánh giá."}},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))
    question = provider.question(json.dumps({
        "action": "CLARIFY", "validation_error": "WRONG_SKILL",
        "required_question_contract": {"mode": "DESIGN", "criterion_ids": ["c1"], "depth": 2, "evidence_scope": "cart"},
    }))
    assert (question.mode, question.depth, question.criterion_ids, question.evidence_scope) == ("DESIGN", 2, ["c1"], "cart")
    assert provider.review_question(json.dumps({"question": question.text})).verdict == "WRONG_SKILL"


@pytest.mark.parametrize("interaction_mode", ["TEXT", "VOICE"])
def test_focused_clarification_generates_only_text_under_the_prior_contract(interaction_mode):
    lm = dspy.utils.DummyLM([{"text": "Với truy vấn trên, điều kiện trạng thái ảnh hưởng thế nào đến khách chưa có đơn?"}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))
    question = provider.question(json.dumps({
        "action": "CLARIFY",
        "interaction_mode": interaction_mode,
        "objective": {"skill_id": "sql", "criteria": [{"criterion_id": "c1", "description": "Giữ khách chưa có đơn"}]},
        "required_question_contract": {
            "mode": "TECHNICAL_EXPLANATION", "criterion_ids": ["c1"], "depth": 2, "evidence_scope": "orders",
        },
        "history": [{"question": "Em dùng truy vấn nào để giữ khách chưa có đơn?", "answer": "Em dùng LEFT JOIN."}],
        "clarification_focus": {"criterion_id": "c1", "missing_details": ["Tác động của bộ lọc trạng thái"]},
        "candidate_background": "UNRELATED_ANDROID_EXPERIENCE",
    }, ensure_ascii=False))

    assert (question.mode, question.depth, question.criterion_ids, question.evidence_scope) == (
        "TECHNICAL_EXPLANATION", 2, ["c1"], "orders",
    )
    assert len(lm.history) == 1
    prompt = lm.history[0]["messages"][-1]["content"]
    assert "Em dùng LEFT JOIN." in prompt and "Tác động của bộ lọc trạng thái" in prompt
    assert "UNRELATED_ANDROID_EXPERIENCE" not in prompt and interaction_mode in prompt


def test_judge_retry_exposes_numbered_evidence_for_single_paragraph():
    from adaptive_questioning.evidence.dspy_modules import build_judge_stage1_inputs

    answer = "Tôi viết các kịch bản. Đồng nghiệp tổ chức thư mục."
    context = {"turn": {"answer": answer}, "answer_lines": [{"line": 1, "text": answer}],
               "validation_error": "Evidence excerpt not found in candidate answer"}
    inputs = build_judge_stage1_inputs(json.dumps(context))
    assert json.loads(inputs["candidate_answer"])["answer_lines"] == "1: " + answer


@pytest.mark.parametrize("last_line,expected", [(1, "Tôi dùng Kafka cho mọi pipeline."), (9, None)])
def test_indexed_reassessment_resolves_only_original_lines(last_line, expected):
    from adaptive_questioning.evidence.assessment import validate_judgment
    from adaptive_questioning.evidence.models import Turn

    answer = "Tôi dùng Kafka cho mọi pipeline."
    observation = {"criterion_id": "c1", "observation": "CONTRADICTS", "performance": "BELOW",
                   "rationale": "Ứng viên chọn một công cụ cho mọi yêu cầu.", "response_excerpt": "trích sai"}
    observation["response_line_range"] = [1, last_line]
    lm = dspy.utils.DummyLM([{"assessment": {"observations": [observation]}}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    turn = Turn.model_construct(answer=answer, submitted_code=None, question=Question.model_construct(criterion_ids=["c1"]))
    context = {"turn": {"answer": answer}, "answer_lines": [{"line": 1, "text": answer}],
               "validation_error": "Evidence excerpt not found in candidate answer"}
    judgment = provider.judge(json.dumps(context))
    if expected:
        validate_judgment(judgment, turn)
        assert judgment.observations[0].response_excerpt == expected
    else:
        with pytest.raises(ValueError, match="Evidence excerpt not found"):
            validate_judgment(judgment, turn)


@pytest.mark.parametrize("second_verdict", ["ALIGNED", "WRONG_SKILL", "GIVES_SOLUTION"])
def test_disputed_skill_verdict_requires_a_fresh_content_review(second_verdict):
    lm = dspy.utils.DummyLM([
        {"review": {"verdict": "WRONG_SKILL", "reason": "CV không ghi Swift."}},
        {"review": {"verdict": second_verdict, "reason": "Đã đối chiếu với tiêu chí và đề bài."}},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    review = provider.review_question(json.dumps({
        "question": "Bạn lập danh sách bằng SwiftUI thế nào?", "action": "CLARIFY",
        "criterion": {"description": "Tạo màn hình danh sách iOS"},
        "history": [{"question": "Tạo màn hình trong SwiftUI", "answer": "Tôi dùng Android"}],
        "verification_context": {"jd_excerpt": "iOS or Android"},
    }))
    assert review.verdict == second_verdict and len(lm.history) == 2
    assert "iOS or Android" in lm.history[-1]["messages"][-1]["content"]


@pytest.mark.parametrize("selected,passed", [(2, True), (0, False), (3, False)])
def test_unverified_judgment_needs_an_independent_passage_selection(selected, passed):
    from adaptive_questioning.evidence.assessment import validate_judgment
    from adaptive_questioning.evidence.models import Turn

    answer = "Đồng nghiệp chọn Spark. Tôi dùng Kafka cho mọi pipeline."
    obs = {"criterion_id": "c1", "observation": "CONTRADICTS", "performance": "BELOW",
           "rationale": "Ứng viên áp dụng Kafka cho mọi tình huống.", "response_line_range": [8, 8]}
    lm = dspy.utils.DummyLM([{"assessment": {"observations": [obs]}}, {"passage": selected}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    turn = Turn.model_construct(answer=answer, submitted_code=None, question=Question.model_construct(criterion_ids=["c1"]))
    context = {"turn": {"answer": answer}, "answer_lines": [{"line": 1, "text": answer}],
               "objective": {"criteria": [{"criterion_id": "c1", "description": "Chọn công cụ cho pipeline"}]},
               "validation_error": "Evidence excerpt not found in candidate answer"}
    judgment = provider.judge(json.dumps(context))
    assert len(lm.history) == 2
    if passed:
        validate_judgment(judgment, turn)
        assert judgment.observations[0].response_excerpt == "Tôi dùng Kafka cho mọi pipeline."
    else:
        with pytest.raises(ValueError, match="Evidence excerpt not found"):
            validate_judgment(judgment, turn)


def test_malformed_review_is_rejudged_with_same_task_and_constrained_verdict():
    lm = dspy.utils.DummyLM([{"review": {"verdict": "NOT_A_VERDICT"}}, {"verdict": "UNANSWERABLE"}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    draft = "Đầu vào nào làm đoạn mã này trả sai?"
    verdict = provider.review_question(json.dumps({"question": draft}, ensure_ascii=False))
    assert verdict.verdict == "UNANSWERABLE"
    assert all(draft in item["messages"][-1]["content"] for item in lm.history)


def test_length_of_review_explanation_cannot_change_its_verdict():
    from adaptive_questioning.evidence.provider import AlignmentReview
    verdict = AlignmentReview(verdict="WRONG_SKILL", reason="Lệch tiêu chí. " * 30)
    assert verdict.verdict == "WRONG_SKILL" and len(verdict.reason) == 300


def test_diagnostic_solution_leak_is_not_overridden_by_adjudication():
    lm = dspy.utils.DummyLM([
        {"review": {"verdict": "GIVES_SOLUTION", "reason": "Đề đưa sẵn truy vấn của lượt trước."}},
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    review = provider.review_question(json.dumps({
        "question": "Cho truy vấn có LEFT JOIN, kết quả của khách chưa có đơn là gì?",
        "action": "ASK_EASIER", "history": [{"question": "Viết truy vấn đếm đơn.",
                                            "answer": "Em chưa biết viết truy vấn."}],
    }, ensure_ascii=False))
    assert review.verdict == "GIVES_SOLUTION"
    assert len(lm.history) == 1
    assert "Em chưa biết viết truy vấn." in lm.history[0]["messages"][-1]["content"]


@pytest.mark.parametrize("verdict,text", [
    ("INSUFFICIENT_EVIDENCE", "Trong CV em đã dùng Spring Boot để xác thực địa chỉ. Em chọn quy tắc nào?"),
    ("UNANSWERABLE", "Đơn hàng thiếu địa chỉ. Server bắt buộc phải từ chối hay vẫn lưu?"),
])
def test_initial_review_receives_cv_and_requires_business_rules(verdict, text):
    lm = dspy.utils.DummyLM([{"review": {"verdict": verdict, "reason": "Thiếu căn cứ."}}])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    result = provider.review_question(json.dumps({
        "action": "INITIAL", "question": text, "cv_evidence": ["Em xây API bằng Java."],
        "request_required_checks": True,
    }, ensure_ascii=False))
    assert result.verdict == verdict
    messages = lm.history[0]["messages"]
    assert "business rule" in messages[0]["content"]
    assert "Em xây API bằng Java." in messages[-1]["content"]


@pytest.mark.parametrize("text,requires_code,is_valid", [
    ("Trong Python, bạn viết một dòng lệnh để tính tổng số phút như thế nào?", False, False),
    ("Giá trị số dùng để làm gì trong một phép tính tổng?", True, False),
    ("Giải thích biến tích lũy dùng để làm gì khi tính tổng các số.", False, True),
])
def test_foundation_probe_checks_the_requested_work(text, requires_code, is_valid):
    question = Question(text=text, mode="CODING", depth=1, criterion_ids=["c1"],
                        evidence_scope="prior-step", requires_code=requires_code)
    context = {"action": "ASK_EASIER", "interaction_mode": "TEXT",
               "required_question_contract": {"mode": "CODING", "depth": 1, "criterion_ids": ["c1"]}}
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
    contract = {"mode": "CODING", "depth": 1, "criterion_ids": ["c1"]}
    question = Question(text=text, evidence_scope="prerequisite", **contract)
    context = {"action": "ASK_EASIER", "required_question_contract": contract, "interaction_mode": "TEXT",
               "history": [{"question": previous, "answer": "Em chưa làm được."}]}
    assert (not question_errors(question, context)) == valid


@pytest.mark.parametrize("action", ["INITIAL", "CLARIFY"])
@pytest.mark.parametrize("text,valid", [
    ("Bạn lưu bản nháp ở đâu và gắn nó với cái gì để mở lại trên máy khác?", False),
    ("JD yêu cầu đánh đổi khi lưu nháp. Bạn lưu nháp ở đâu và gắn với cái gì?", False),
    ("Máy thứ hai đăng nhập lại. Bạn sẽ lấy đúng bản nháp của người dùng bằng cách nào?", True),
])
def test_l4_question_requires_a_design_mechanism(text, valid, action):
    contract = {"mode": "DESIGN", "depth": 4, "criterion_ids": ["c1"]}
    question = Question(text=text, evidence_scope="draft-sync", **contract)
    context = {"action": action, "required_question_contract": contract, "interaction_mode": "TEXT"}
    assert (not question_errors(question, context)) == valid


@pytest.mark.parametrize("text,valid", [
    ("Với trường số lượng từ 1 đến 10, em sẽ chọn những giá trị cụ thể nào để kiểm thử?", False),
    ("Chỉ xét phía ngoài giới hạn trên 10. Giá trị nguyên gần giới hạn đó nhất là bao nhiêu?", True),
])
def test_clarification_rejects_near_duplicate_but_accepts_a_narrower_probe(text, valid):
    contract = {"mode": "TECHNICAL_EXPLANATION", "depth": 2, "criterion_ids": ["c1"]}
    question = Question(text=text, evidence_scope="cart", **contract)
    context = {
        "action": "CLARIFY", "required_question_contract": contract, "interaction_mode": "TEXT",
        "history": [{"question": "Số lượng hợp lệ từ 1 đến 10. Với trường số lượng này, "
                                  "em sẽ chọn những giá trị nào để kiểm thử?"}],
    }
    assert (not question_errors(question, context)) == valid


def test_debugging_clarification_reuses_published_code_and_discards_unasked_fix(setup, monkeypatch):
    from adaptive_questioning.evidence.models import Action
    from adaptive_questioning.evidence.provider import AlignmentReviewWithChecks
    from test_evidence_workflow import skill_with_task

    provider, engine, _ = setup
    code = "```js\nload(id).then(setItems);\n```"
    original = provider.question
    answers = []

    def draft(context):
        question = original(context)
        if json.loads(context)["action"] == "INITIAL":
            question.text = f"{code}\n\nVì sao dữ liệu hiển thị có thể lệch mục đang được chọn?"
        else:
            question.text = "Khi bỏ chọn một mục, thao tác nào trong đoạn mã ở trên vẫn có thể cập nhật danh sách và vì sao?"
        return question

    def judge(context):
        answers.append(json.loads(context)["assessment_requirements"])
        return original_judge(context)

    original_judge = provider.judge
    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", lambda _: AlignmentReviewWithChecks(
        verdict="ALIGNED", required_checks=["Chỉ ra nguồn ghi danh sách.", "Đề xuất cách sửa."]))
    monkeypatch.setattr(provider, "judge", judge)
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    first = start(engine, [skill_with_task("javascript", "Chẩn đoán bộ lọc hiển thị sai")]).snapshot
    second = answer(engine, first, "Em thấy thứ tự có vấn đề.").snapshot
    assert [item["check"] for item in answers[0]] == ["Chỉ ra nguồn ghi danh sách."]
    assert second.pending_turn.action == Action.CLARIFY
    assert second.pending_turn.question.text.startswith(code)
    assert second.pending_turn.question.evidence_scope == first.pending_turn.question.evidence_scope


def test_diagnostic_cannot_substitute_previous_code_for_an_unshown_new_snippet():
    question = Question(text="Đoạn mã sau đây thay đổi kết quả thế nào?", mode="DEBUGGING",
                        depth=2, criterion_ids=["c1"], evidence_scope="existing")
    context = {"action": "CLARIFY", "interaction_mode": "TEXT",
               "history": [{"question": "```js\nload(id).then(setItems);\n```"}]}
    assert include_previous_diagnostic_code(question, context) is question


def test_async_filter_opening_uses_request_selection_and_marks_scenario_as_hypothetical():
    context = {
        "action": "INITIAL", "interaction_mode": "TEXT", "async_filter_diagnosis_opening": True,
        "required_question_contract": {"mode": "DEBUGGING", "depth": 3, "criterion_ids": ["root-cause"]},
        "verification_context": {"jd_excerpt": "Chẩn đoán lỗi bộ lọc", "detail_to_verify": "lọc danh sách"},
        "cv_evidence": ["Em từng làm trang lọc danh sách."],
    }
    question = scoped_async_filter_opening(context)
    assert "CV có ghi" in question.text and "Giả sử" in question.text
    assert "selectedIds.join" in question.text and "render(items);" in question.text
    assert not question.requires_code and not question_errors(question, context)


@pytest.mark.parametrize("guarded", [False, True])
def test_async_application_probe_states_response_order_and_uses_the_old_snippet(guarded):
    code = "```js\nfetch(url).then(showResults);\n```"
    if guarded:
        code = code.replace("fetch", "const controller = new AbortController();\nfetch")
    context = {
        "action": "ASK_EASIER", "interaction_mode": "TEXT", "diagnosis_only": True,
        "required_question_contract": {"mode": "DEBUGGING", "depth": 2, "criterion_ids": ["c1"]},
        "history": [{"question": f"{code}\nVì sao bộ lọc có thể hiển thị sai?"}],
        "objective": {"claim": "Chẩn đoán bộ lọc xử lý kết quả bất đồng bộ"},
    }
    question = scoped_diagnostic_question(context)
    if guarded:
        assert question is None
        return
    assert question.text.startswith(code)
    assert "yêu cầu mới trả về trước" in question.text
    assert question.depth == 2
    assert not question_errors(question, context)


@pytest.mark.parametrize("field,high,expected", [
    ("Số lượng", "10", True), ("Nhiệt độ", "10", False), ("Số lượng", "10.5", False),
])
def test_boundary_probe_asks_one_adjacent_case_only_for_discrete_inputs(field, high, expected):
    context = {
        "action": "CLARIFY", "interaction_mode": "TEXT",
        "required_question_contract": {"mode": "TECHNICAL_EXPLANATION", "depth": 2,
                                       "criterion_ids": ["c1"], "evidence_scope": "limits"},
        "history": [{"question": f"{field} hợp lệ từ 1 đến {high}. Bạn sẽ chọn các giá trị nào để kiểm thử?"}],
        "objective": {"claim": "Áp dụng phân tích giá trị biên cho trường nhập."},
    }
    question = scoped_diagnostic_question(context)
    assert (question is not None) == expected
    if question:
        assert "ngay ngoài cận dưới" in question.text
        assert not question_errors(question, context)


def test_draft_recovery_prerequisite_keeps_identity_open_and_uses_the_active_criterion():
    criterion = {"description": "Thiết kế cách khôi phục đúng bản nháp khi đổi thiết bị."}
    context = {
        "action": "ASK_EASIER", "interaction_mode": "TEXT", "open_draft_recovery_design": True,
        "required_question_contract": {"mode": "DESIGN", "depth": 3, "criterion_ids": ["recover"]},
        "history": [{"question": "Cơ chế lưu nháp sẽ hoạt động thế nào khi đổi thiết bị?"}],
        "objective": {"criteria": [criterion]},
    }
    question = scoped_diagnostic_question(context)
    assert question.depth == 3
    assert question.criterion_ids == ["recover"]
    assert "hai bản nháp" in question.text and "tài khoản" not in question.text
    assert not question_errors(question, context)
    assert scoped_diagnostic_question(context | {
        "objective": {"criteria": [{"description": "Phân tích đánh đổi giữa hai cách lưu."}]},
    }) is None


def test_boundary_clarification_rejects_rephrased_request_for_all_values():
    contract = {"mode": "TECHNICAL_EXPLANATION", "depth": 2, "criterion_ids": ["c1"], "evidence_scope": "limits"}
    context = {
        "action": "CLARIFY", "interaction_mode": "TEXT", "required_question_contract": contract,
        "history": [{"question": "Với ô nhập số lượng, bạn sẽ chọn những giá trị nào để kiểm thử và vì sao?"}],
        "objective": {"claim": "Áp dụng phân tích giá trị biên để kiểm thử số lượng sản phẩm."},
    }
    repeated = Question(text="Bạn sẽ chọn những giá trị số lượng nào để kiểm thử cho khoảng hợp lệ 1 đến 10?",
                        **contract)
    assert any("repeats substantially" in item for item in question_errors(repeated, context))
    narrower = repeated.model_copy(update={"text": "Bạn chọn giá trị nào ngay ngoài cận dưới?"})
    assert not question_errors(narrower, context)


def test_missing_material_failure_does_not_force_all_later_attempts_into_snippet_repair(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    flags = []

    def generate(context):
        flags.append(bool(json.loads(context).get("needs_problem_material")))
        if len(flags) == 2:
            raise ValueError("Snippet repair returned no material")
        question = original(context)
        if len(flags) == 1:
            question.text = "Đoạn mã sau trả về giá trị nào cho đầu vào rỗng?"
        return question

    monkeypatch.setattr(provider, "question", generate)
    result = start(engine)
    assert result.public.pending_turn and flags == [False, True, False]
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


@pytest.mark.parametrize("repair", [True, False])
def test_correct_metadata_cannot_bypass_criterion_review(setup, monkeypatch, repair):
    provider, engine, _ = setup
    blueprint = provider.blueprint
    generate = provider.question
    criterion = "Chọn dữ liệu thử để phát hiện hàm kiểm tra email chấp nhận đầu vào sai."
    wrong = "Bạn viết hàm kiểm tra email bằng Python thế nào?"
    focused = "Hàm chấp nhận mọi chuỗi có @. Theo yêu cầu email phải có tên miền. Bạn chọn đầu vào nào để phát hiện lỗi?"

    def plan(context):
        result = blueprint(context)
        target = result.objectives[0].criteria[0]
        target.description = criterion
        target.expected_evidence = target.at_target = "Một đầu vào có @ nhưng thiếu tên miền."
        return result

    def draft(context):
        result = generate(context)
        previous = json.loads(context).get("rejected_draft")
        result.text = focused if repair and previous == wrong else wrong
        return result

    # Exercise the DSPy reviewer interface offline, including rejection and regeneration.
    lm = dspy.utils.DummyLM([
        {"review": {"verdict": "WRONG_SKILL", "reason": "Yêu cầu viết hàm thay vì chọn ca kiểm thử."}},
        {"review": {"verdict": "ALIGNED" if repair else "WRONG_SKILL", "reason": ""}},
        {"review": {"verdict": "WRONG_SKILL", "reason": "Vẫn sai kỹ năng."}},
    ])
    lm.adapter = dspy.JSONAdapter()
    review = DSPyAssessmentProvider(lm=lm)
    reviewed = []

    def inspect(context):
        data = json.loads(context)
        assert data["criterion"]["description"] == criterion
        assert data["skill_id"] == "postgresql"
        reviewed.append(data["question"])
        return review.review_question(context)

    monkeypatch.setattr(provider, "blueprint", plan)
    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", inspect)
    if repair:
        assert start(engine).public.pending_turn.question == focused
    else:
        with pytest.raises(QuestionUnavailableError):
            start(engine)
    assert reviewed == ([wrong, focused] if repair else [wrong])


def test_easier_review_gets_previous_depth_and_criterion_specific_diagnostic_instructions(setup, monkeypatch):
    provider, engine, _ = setup
    lm = dspy.utils.DummyLM([{"review": {"verdict": "ALIGNED", "reason": ""}}])
    lm.adapter = dspy.JSONAdapter()
    reviewer = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))
    first = start(engine)
    prior = first.snapshot.pending_turn
    contexts = []

    def review(context):
        contexts.append(json.loads(context))
        return reviewer.review_question(context)

    monkeypatch.setattr(provider, "review_question", review)
    provider.observation, provider.performance = "CONTRADICTS", "BELOW"
    second = answer(engine, first.snapshot)
    diagnostic, = contexts
    assert second.snapshot.pending_turn.action.value == diagnostic["action"] == "ASK_EASIER"
    assert diagnostic["history"][-1]["question"] == prior.question.text
    assert diagnostic["history"][-1]["depth"] == prior.question_depth > diagnostic["question_depth"]
    assert diagnostic["criterion"]["criterion_id"] == prior.question.criterion_ids[0]
    messages = str(lm.history[-1]["messages"])
    assert "Reject an unrelated decision" in messages
    assert "one concrete prerequisite" in messages


def test_ambiguous_debugging_spec_is_repaired_before_delivery(setup, monkeypatch):
    from adaptive_questioning.evidence.dspy_modules import InitialQuestionSignature
    provider, engine, _ = setup
    generate = provider.question
    task = (
        "\n\n```python\ndef second_largest(nums):\n"
        "    return sorted(set(nums))[-2]\n```\n\n"
        "Hãy nêu một đầu vào mà hàm chạy sai và giải thích vì sao."
    )
    ambiguous = "Hàm sau tìm số lớn thứ hai trong danh sách số nguyên." + task
    clarified = (
        "Hàm nhận một danh sách số nguyên và trả về giá trị lớn thứ hai phân biệt. "
        "Nếu không tồn tại giá trị đó, hàm phải trả `None`."
    ) + task
    lm = dspy.utils.DummyLM([
        {"review": {"verdict": "UNANSWERABLE", "reason": "Thiếu quy tắc xử lý phần tử trùng và khi không có số lớn thứ hai."}},
        {"review": {"verdict": "ALIGNED", "reason": "Đã nêu đủ quy tắc biên."}},
    ])
    lm.adapter = dspy.JSONAdapter()
    reviewer = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))
    reviewed = []

    assert "boundary" in InitialQuestionSignature.instructions.lower()

    def draft(context):
        data = json.loads(context)
        result = generate(context)
        if "validation_error" in data:
            assert data["rejected_draft"] == ambiguous
            assert "definitions, or expected behavior" in data["validation_error"]
            assert "Thiếu quy tắc xử lý phần tử trùng" in data["validation_error"]
            result.text = clarified
        else:
            result.text = ambiguous
        return result

    def review(context):
        reviewed.append(json.loads(context)["question"])
        return reviewer.review_question(context)

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", review)
    assert start(engine, skills=[skill("ai_tools_usage")]).public.pending_turn.question == clarified
    assert reviewed == [ambiguous, clarified]
    assert "change the correct answer" in str(lm.history[0]["messages"])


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
    contract = {"mode": "DEBUGGING", "depth": 2, "criterion_ids": ["c1"]}
    question = Question(text=text, evidence_scope="first-positive", **contract)
    errors = question_errors(question, {"required_question_contract": contract, "interaction_mode": mode})
    if missing:
        assert any("missing code snippet" in error for error in errors)
    else:
        assert not errors


def test_next_question_repairs_missing_code_before_delivery(setup, monkeypatch):
    provider, engine, _ = setup
    generate = provider.question
    calls, reviewed = [], []

    def draft(context):
        calls.append(json.loads(context))
        result = generate(context)
        result.text = _MISSING_SNIPPET if len(calls) == 1 else _WITH_SNIPPET
        return result

    def review(context):
        reviewed.append(json.loads(context)["question"])
        return "ALIGNED"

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
    question = Question(text=" ".join(["API"] * (word_count - 1) + ["chậm?"]),
                        criterion_ids=["c1"], mode="DEBUGGING", depth=3, evidence_scope="slow-api")
    context = {"required_question_contract": {"mode": "DEBUGGING", "depth": 3, "criterion_ids": ["c1"]},
               "interaction_mode": "VOICE"}
    errors = question_errors(question, context)
    assert bool(errors) == rejected
    if rejected:
        assert "Do not truncate" in errors[0]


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
    assert turn.mode == calls[0]["required_question_contract"]["mode"]
    assert pending.criterion_ids == calls[0]["required_question_contract"]["criterion_ids"]
    assert {"mode", "question_depth", "target_criteria", "required_evidence_scope", "remaining_questions"}.isdisjoint(calls[0])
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


def test_failed_next_question_returns_503_and_retry_preserves_answer_and_snapshot(setup, monkeypatch):
    provider, engine, _ = setup
    provider.criterion_count = 2
    initial = start(engine).snapshot
    saved = initial.model_dump_json()
    original = provider.question

    def invalid(context):
        question = original(context)
        question.evidence_scope = ""
        return question

    monkeypatch.setattr(provider, "question", invalid)
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = engine
    payload = {"snapshot": initial.model_dump(mode="json"), "turn_id": initial.pending_turn.turn_id,
               "expected_state_version": initial.state_version, "candidate_response": "EXPLAIN ANALYZE"}
    with TestClient(app) as client:
        failed = client.post('/api/v2/interview/respond', json=payload)
        assert failed.status_code == 503
        assert "giữ nguyên" in failed.json()["detail"]
        assert "bounded retry" not in failed.json()["detail"]
        assert initial.model_dump_json() == saved
        monkeypatch.setattr(provider, "question", original)
        retried = client.post('/api/v2/interview/respond', json=payload)
        assert retried.status_code == 200
        result = retried.json()
        assert len(result["snapshot"]["turns"]) == 1
        assert result["snapshot"]["turns"][0]["answer"] == payload["candidate_response"]
        assert result["snapshot"]["state_version"] == initial.state_version + 1


def test_deferred_answer_is_graded_once_when_question_generation_fails(setup, monkeypatch):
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
            "snapshot": initial.model_dump(mode="json"), "turn_id": initial.pending_turn.turn_id,
            "expected_state_version": initial.state_version, "candidate_response": "EXPLAIN ANALYZE",
            "defer_question": True,
        })
        assert submitted.status_code == 200
        saved = submitted.json()
        assert saved["public"]["awaiting_question"] and saved["public"]["pending_turn"] is None
        assert saved["public"]["turns"][0]["answer"] == "EXPLAIN ANALYZE"
        assert saved["snapshot"]["turns"][0]["judgment"]
        assert len(judgments) == 1 and not drafts

        generation = {"snapshot": saved["snapshot"], "expected_state_version": saved["public"]["state_version"]}
        failed = client.post('/api/v2/interview/next-question', json=generation)
        assert failed.status_code == 503
        assert len(judgments) == 1 and len(drafts) == 3
        stale = client.post('/api/v2/interview/next-question', json={**generation, "expected_state_version": 0})
        assert stale.status_code == 422
        assert len(drafts) == 3

        stopped = client.post('/api/v2/interview/stop', json=saved["snapshot"]).json()["public"]
        assert stopped["is_finished"] and not stopped["awaiting_question"]
        assert stopped["turns"] == saved["public"]["turns"]

        monkeypatch.setattr(provider, "question", generate)
        retried = client.post('/api/v2/interview/next-question', json=generation)
        assert retried.status_code == 200
        resumed = retried.json()["public"]
        assert not resumed["awaiting_question"] and resumed["pending_turn"]["turn_id"] != initial.pending_turn.turn_id
        assert resumed["state_version"] == saved["public"]["state_version"] + 1
        assert resumed["turns"] == saved["public"]["turns"]
        assert len(judgments) == 1


def test_clarification_retry_receives_the_exact_persisted_scope(setup, monkeypatch):
    provider, engine, _ = setup
    provider.observation, provider.performance = "UNCLEAR", "UNDETERMINED"
    initial = start(engine).snapshot
    original = provider.question
    calls = []

    def question(context):
        calls.append(json.loads(context))
        result = original(context)
        if len(calls) == 1:
            result.evidence_scope = "a-different-case"
        return result

    monkeypatch.setattr(provider, "question", question)
    result = answer(engine, initial)
    expected = initial.pending_turn.question.evidence_scope
    assert calls[1]["required_question_contract"]["evidence_scope"] == expected
    assert "CLARIFY must preserve" in calls[1]["validation_error"]
    assert result.snapshot.pending_turn.question.evidence_scope == expected


def test_retry_distinguishes_rejected_draft_repeat_and_preserves_prior_review_reason(setup, monkeypatch):
    provider, engine, _ = setup
    original = provider.question
    calls = []
    reviews = []
    wrong_depth = "Trong Python, từ khóa yield dùng để làm gì?"
    repaired = "Khi luồng dữ liệu vượt RAM, bạn điều chỉnh hàm vừa viết thế nào và đánh đổi chi phí gì?"

    def draft(context):
        data = json.loads(context)
        calls.append(data)
        question = original(context)
        question.text = repaired if len(calls) == 3 else wrong_depth
        return question

    def review(context):
        q_text = json.loads(context)["question"]
        reviews.append(q_text)
        return {"verdict": "WRONG_DEPTH", "reason": "Độ sâu chưa đạt L3"} if q_text == wrong_depth else "ALIGNED"

    monkeypatch.setattr(provider, "question", draft)
    monkeypatch.setattr(provider, "review_question", review)

    result = start(engine)
    assert result.public.pending_turn.question == repaired
    assert reviews == [wrong_depth, repaired]
    assert "Match the requested depth" in calls[1]["validation_error"]
    assert "repeats a previously rejected question" in calls[2]["validation_error"]
    assert "Previous rejection to fix:" in calls[2]["validation_error"]
    assert "Độ sâu chưa đạt L3" in calls[2]["validation_error"]
