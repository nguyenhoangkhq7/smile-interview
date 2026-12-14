"""Tests for interview realism, VOICE framing, prompt-cache stability, and Pure Calibrated V1 DSPy."""
import json

import dspy
import pytest

from adaptive_questioning.evidence.code_runner import CodingSpec, CodingTestCase
from adaptive_questioning.evidence.coding_verification import (
    SQL_FREE_RUN_NO_SCHEMA_NOTICE,
    run_sample_code,
)
from adaptive_questioning.evidence.conversation import (
    ACKNOWLEDGMENT,
    MAX_FEEDBACK_LENGTH,
    MAX_PRACTICE_FEEDBACK_LENGTH,
    fit_feedback_length,
)
from adaptive_questioning.evidence.dspy_modules import build_judge_inputs
from adaptive_questioning.evidence.excerpts import source_excerpt
from adaptive_questioning.evidence.models import Action, Mode, Observation, Question, StartRequest
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.question_calibration import question_guidance_for
from adaptive_questioning.evidence.question_validation import (
    VOICE_FRAMING_WORD_ALLOWANCE,
    VOICE_MAX_WORDS,
    VOICE_SOFT_MAX_WORDS,
    single_question,
    validate_question,
    voice_word_limits,
)
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR, load_all_compiled_modules
from local_code_runner import LocalSubprocessCodeRunner
from test_calibrated_interview import _reading
from test_evidence_workflow import answer, setup, skill, start


def _contract(mode=Mode.DESIGN, depth=3, difficulty=2, **extra):
    return {
        "mode": mode,
        "depth": depth,
        "difficulty": difficulty,
        "evidence_role": "TARGET",
        "variant_id": "target",
        "criterion_ids": ["c1"],
        **extra,
    }


def test_practice_feedback_trims_at_sentence_boundary_instead_of_discarding(setup, monkeypatch):
    s1 = "Bạn đã chọn đúng hướng dùng composite index theo cột lọc trước và sắp xếp sau."
    s2 = "Cách lý giải về chi phí ghi thêm trên mỗi lệnh INSERT và UPDATE cũng rất sát thực tế vận hành."
    s3 = "Tuy nhiên bạn cần kiểm tra thêm ca truy vấn chỉ lọc theo cột thứ hai trong chỉ mục để tránh bỏ sót."
    s4 = " " + "Phần mở rộng thêm quá giới hạn độ dài để kiểm tra cắt gọn theo ranh giới câu hoàn chỉnh. " * 6
    overlong = f"{s1} {s2} {s3}{s4}"
    assert len(overlong) > MAX_PRACTICE_FEEDBACK_LENGTH

    trimmed = fit_feedback_length(overlong, max_length=MAX_PRACTICE_FEEDBACK_LENGTH, allow_sentence_trim=True)
    assert len(trimmed) <= MAX_PRACTICE_FEEDBACK_LENGTH
    assert trimmed.startswith(s1)
    assert trimmed.endswith((".", "!", "?"))
    assert trimmed != ACKNOWLEDGMENT

    no_punct = "a" * (MAX_PRACTICE_FEEDBACK_LENGTH + 20)
    assert fit_feedback_length(no_punct, max_length=MAX_PRACTICE_FEEDBACK_LENGTH, allow_sentence_trim=True) == ACKNOWLEDGMENT
    assert fit_feedback_length(overlong, max_length=MAX_FEEDBACK_LENGTH, allow_sentence_trim=False) == ACKNOWLEDGMENT

    provider, engine, _ = setup
    original_judge = provider.judge

    def long_practice_judge(context):
        judgment = original_judge(context)
        judgment.feedback = overlong
        return judgment

    monkeypatch.setattr(provider, "judge", long_practice_judge)
    started = engine.start(StartRequest(
        session_id="practice-trim-fb",
        skills=[skill("postgresql")],
        config={"session_purpose": "PRACTICE", "max_questions": 2},
    ))
    graded = answer(engine, started.snapshot, "Em dùng EXPLAIN ANALYZE và đánh chỉ mục phù hợp.")
    saved_fb = graded.public.turns[0].feedback
    assert saved_fb == trimmed
    assert saved_fb != ACKNOWLEDGMENT


def test_voice_word_limits_grant_framing_budget_only_when_jd_or_cv_framing_required():
    base_contract = _contract(mode=Mode.DESIGN, depth=3, difficulty=2)
    assert voice_word_limits({"required_question_contract": base_contract}) == (VOICE_MAX_WORDS, VOICE_SOFT_MAX_WORDS)

    jd_ctx = {
        "required_question_contract": base_contract,
        "interaction_mode": "VOICE",
        "verification_context": {"jd_excerpt": "Thiết kế API chịu tải cao."},
        "history": [],
    }
    assert voice_word_limits(jd_ctx) == (
        VOICE_MAX_WORDS + VOICE_FRAMING_WORD_ALLOWANCE,
        VOICE_SOFT_MAX_WORDS + VOICE_FRAMING_WORD_ALLOWANCE,
    )

    both_ctx = {
        **jd_ctx,
        "verification_context": {"jd_excerpt": "Thiết kế API chịu tải cao.", "detail_to_verify": "Cơ chế idempotency"},
        "cv_evidence": ["Từng xây dựng hệ thống xử lý đơn hàng."],
    }
    assert voice_word_limits(both_ctx) == (
        VOICE_MAX_WORDS + 2 * VOICE_FRAMING_WORD_ALLOWANCE,
        VOICE_SOFT_MAX_WORDS + 2 * VOICE_FRAMING_WORD_ALLOWANCE,
    )

    lead = "Vị trí này yêu cầu xử lý tải cao. Trong CV bạn có làm hệ thống đơn hàng."
    filler_count = 110 - len(lead.split()) - 1
    q_text = f"{lead} " + " ".join(["hệ"] * filler_count) + " sao?"
    assert len(q_text.split()) == 110
    outcome = validate_question(
        Question(text=q_text, evidence_scope="jd-cv-voice", **base_contract),
        both_ctx,
    )
    assert outcome.all_errors == []

    followup_ctx = {**both_ctx, "history": [{"question": {"text": "Q1"}, "answer": "A1"}]}
    assert voice_word_limits(followup_ctx) == (VOICE_MAX_WORDS, VOICE_SOFT_MAX_WORDS)


@pytest.mark.parametrize("text", [
    "Hãy thiết kế cơ chế phân vùng dữ liệu và so sánh đánh đổi độ trễ với tính nhất quán?",
    "Bạn sẽ đề xuất chiến lược cache nào và so sánh chi phí bộ nhớ với phương án truy vấn trực tiếp?",
    "Hãy đề xuất cấu trúc hàng đợi và so sánh ưu nhược điểm với xử lý đồng bộ?",
    "Hãy điều chỉnh giải pháp lưu trạng thái và so sánh trade-offs khi lưu lượng tăng gấp mười?",
])
def test_single_question_allows_integrated_tradeoff_justification(text):
    assert single_question(text)


@pytest.mark.parametrize("text", [
    "Em hãy phân tích nguyên nhân chính gây chậm và đề xuất một câu lệnh SQL cụ thể để tối ưu truy vấn.",
    "Hãy viết hàm kiểm tra email và so sánh hai hệ quản trị PostgreSQL với MySQL.",
    "Hãy viết hàm sắp xếp và kiểm thử các ca biên.",
])
def test_single_question_still_rejects_separate_work_products(text):
    assert not single_question(text)


def test_voice_excerpt_punctuation_tolerance_preserves_verbatim_source_and_rejects_alterations():
    transcript = "Em nghĩ là, dùng composite index, theo cột status rồi mới tới created_at."
    no_commas = "dùng composite index theo cột status rồi mới tới created_at"

    assert source_excerpt(no_commas, transcript, allow_punctuation_tolerance=False) is None
    resolved = source_excerpt(no_commas, transcript, allow_punctuation_tolerance=True)
    assert resolved == "dùng composite index, theo cột status rồi mới tới created_at."

    for bad in [
        "dùng composite index ... created_at",
        "dùng composite index… created_at",
        "dùng composite indexes theo cột status",
        "dung composite index theo cot status",
        "DÙNG COMPOSITE INDEX theo cột status",
        "dùng composite index và Redis",
    ]:
        assert source_excerpt(bad, transcript, allow_punctuation_tolerance=True) is None


def test_voice_workflow_accepts_stt_punctuation_difference_without_retry(setup, monkeypatch):
    provider, engine, _ = setup
    started = start(engine, interaction_mode="VOICE")
    transcript = "Em dùng, EXPLAIN ANALYZE, để xem kế hoạch thực thi."
    original_judge = provider.judge
    calls = []

    def voice_judge(context):
        calls.append(json.loads(context))
        judgment = original_judge(context)
        judgment.observations[0].response_excerpt = "Em dùng EXPLAIN ANALYZE để xem kế hoạch thực thi"
        return judgment

    monkeypatch.setattr(provider, "judge", voice_judge)
    result = answer(engine, started.snapshot, transcript)
    assert len(calls) == 1
    assert result.snapshot.turns[0].judgment.observations[0].response_excerpt == transcript


def test_design_guidance_keeps_voice_concise():
    text_guidance = " ".join(question_guidance_for(
        mode=Mode.DESIGN, action=Action.INITIAL, interaction_mode="TEXT", depth=4, has_history=False,
    ))
    voice_guidance = " ".join(question_guidance_for(
        mode=Mode.DESIGN, action=Action.INITIAL, interaction_mode="VOICE", depth=4, has_history=False,
    ))
    assert "Spoken facts only" in voice_guidance
    assert "Spoken facts only" not in text_guidance


def test_compiled_dspy_manifest_loads_all_five_calibrated_v1_modules():
    bp_mod, bp_rev, q_mod, rev_mod, j_mod = load_all_compiled_modules(DEFAULT_COMPILED_DIR)
    assert len(bp_mod.demos) >= 2
    assert len(bp_rev.demos) >= 1
    assert len(q_mod.demos) >= 4
    assert len(rev_mod.demos) >= 3
    assert len(j_mod.demos) >= 2


def test_secondary_observations_are_safely_stripped_without_failing_primary(setup, monkeypatch):
    provider, engine, _ = setup
    provider.criterion_count = 2
    started = start(engine, [skill("python")])
    obj_id = started.snapshot.queue[0]
    c1, c2 = [c.criterion_id for c in started.snapshot.objectives[obj_id].objective.criteria]

    candidate_answer = "Em dùng dict để giữ thứ tự. Độ phức tạp O(n). Và em dùng Redis."
    original_judge = provider.judge
    calls = []

    def noisy_secondary_judge(context):
        calls.append(json.loads(context))
        judgment = original_judge(context)
        judgment.secondary_observations = [Observation(
            criterion_id=c2,
            response_excerpt="Đoạn bịa không có trong câu trả lời.",
            observation="SUPPORTS",
            performance="AT_TARGET",
            rationale="Ứng viên giải thích độ phức tạp.",
        )]
        return judgment

    monkeypatch.setattr(provider, "judge", noisy_secondary_judge)
    after = answer(engine, started.snapshot, candidate_answer)
    assert len(calls) == 1
    assert after.snapshot.turns[0].judgment.secondary_observations == []
    assert c2 not in after.snapshot.objectives[obj_id].criterion_results


def test_static_system_prompt_prefix_remains_byte_identical_for_prompt_caching():
    base_q_ctx = {
        "objective": {
            "skill_id": "rest_api",
            "claim": "Thiết kế API idempotent",
            "target_depth": 3,
            "target_difficulty": 2,
            "criteria": [{
                "criterion_id": "c1",
                "expected_evidence": "Dùng khóa định danh theo request ở kho dùng chung",
                "below_target": "Tạo giao dịch mới mỗi lần retry",
                "at_target": "Dùng khóa định danh theo request ở kho dùng chung",
                "above_target": "Xử lý tranh chấp đồng thời",
                "essential": True,
            }],
        },
        "required_question_contract": _contract(mode="DESIGN", depth=3, difficulty=2),
        "interaction_mode": "TEXT",
        "action": "INITIAL",
        "depth_definition": "Analysis & Problem Solving",
        "probe_reason": "Collect initial evidence",
        "history": [],
        "prior_observations": [],
        "other_questions": [],
    }
    verif_q_ctx = {
        **base_q_ctx,
        "cv_evidence": ["Xây dựng API thanh toán chống tạo đơn trùng."],
        "verification_context": {"jd_excerpt": "Vị trí cần xử lý retry sau timeout.", "detail_to_verify": "Khóa nhận diện retry"},
    }
    base_review_ctx = {
        "question": "API thanh toán xử lý retry thế nào để không trừ tiền hai lần?",
        "criterion": base_q_ctx["objective"]["criteria"][0],
        "action": "INITIAL",
        "mode": "DESIGN",
        "interaction_mode": "TEXT",
        "variant_contract": base_q_ctx["required_question_contract"],
        "history": [],
    }
    q_reply = {"question": {"text": "API thanh toán nhận diện retry thế nào?", "evidence_scope": "idempotency-key"}}
    rev_reply = {"review": _reading(3, 2).model_dump()}
    lm = dspy.utils.DummyLM([q_reply, q_reply, rev_reply, rev_reply])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(DEFAULT_COMPILED_DIR))

    provider.question(json.dumps(base_q_ctx, ensure_ascii=False))
    provider.question(json.dumps(verif_q_ctx, ensure_ascii=False))
    assert lm.history[0]["messages"][:-1] == lm.history[1]["messages"][:-1]

    provider.review_question(json.dumps(base_review_ctx, ensure_ascii=False))
    provider.review_question(json.dumps({**base_review_ctx, "verification_context": verif_q_ctx["verification_context"]}, ensure_ascii=False))
    assert lm.history[2]["messages"][:-1] == lm.history[3]["messages"][:-1]


def test_live_coding_judge_inputs_avoid_duplicating_code_and_strip_coding_spec():
    code = "def solve(xs):\n    return list(dict.fromkeys(xs))"
    transcript = "Em dùng dict.fromkeys để giữ thứ tự O(n)."
    full_answer = f"{code}\n\n{transcript}"
    live_ctx = json.dumps({
        "interaction_mode": "VOICE",
        "objective": {"skill_id": "python", "claim": "Dedup", "target_depth": 2, "criteria": [{"criterion_id": "c1"}]},
        "turn": {
            "action": "INITIAL",
            "question_depth": 2,
            "question_difficulty": 2,
            "question": {
                "text": "Viết hàm solve(xs)",
                "criterion_ids": ["c1"],
                "evidence_scope": "dedup",
                "requires_code": True,
                "coding_spec": {"reference_solution": "SECRET_REF", "hidden_tests": [{"name": "h1"}]},
            },
            "answer": full_answer,
            "submitted_code": code,
            "transcript": transcript,
        },
        "answer_lines": [{"line": i, "text": t} for i, t in enumerate(full_answer.splitlines(), start=1)],
        "prior_observations": [],
        "prior_turns": [],
        "case_notes": [],
    }, ensure_ascii=False)
    stage1 = build_judge_inputs(live_ctx)
    turn_ctx = json.loads(stage1["turn_context"])
    assert "coding_spec" not in turn_ctx["question"]
    assert "SECRET_REF" not in stage1["turn_context"]
    assert turn_ctx["question"]["requires_code"] is True
    cand = json.loads(stage1["candidate_answer"])
    assert "answer" not in cand and "submitted_code" not in cand and "transcript" not in cand
    assert cand["submitted_code_lines"] == [1, 2]
    assert "1: def solve(xs):" in cand["answer_lines"] and transcript in cand["answer_lines"]
    assert stage1["prior_and_repair_context"] == "{}"


def test_sql_free_run_missing_table_attaches_helpful_notice_while_spec_runs_normally():
    runner = LocalSubprocessCodeRunner()
    query = "SELECT id, name FROM users WHERE age >= 18 ORDER BY name ASC;"

    free_res = run_sample_code(code=query, spec=None, language_override="sql", runner=runner)
    assert "no such table: users" in free_res.compile_error
    assert free_res.environment_notice == SQL_FREE_RUN_NO_SCHEMA_NOTICE

    spec = CodingSpec(
        language="sql",
        entry_point="",
        setup_sql="CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, age INTEGER);",
        sample_tests=[CodingTestCase(
            name="adults_sorted",
            input_data="INSERT INTO users VALUES (1, 'Chi', 22), (2, 'An', 16), (3, 'Binh', 18);",
            expected_output='[[3, "Binh"], [1, "Chi"]]',
        )],
    )
    spec_res = run_sample_code(code=query, spec=spec, language_override="sql", runner=runner)
    assert spec_res.compile_error == ""
    assert spec_res.environment_notice == ""
    assert spec_res.passed == 1 and spec_res.total == 1


def test_validate_question_blocks_raw_coding_harness_leakage_in_question_text():
    contract = _contract(mode=Mode.CODING, depth=1, difficulty=1)
    ctx = {"required_question_contract": contract}
    leaked = (
        "Hãy viết truy vấn SQL lấy `product_name` và `price` từ bảng `products`.\n\n"
        "```sql\n-- Setup\nCREATE TABLE products (id INTEGER PRIMARY KEY, product_name TEXT, price REAL);\n"
        "INSERT INTO products VALUES (1, 'A', 50.0);\n-- Entry Point: Write your SELECT query here\n```\n\n"
        'Expected Output: [["D", 200.0], ["B", 150.0]]'
    )
    bad = validate_question(Question(text=leaked, evidence_scope="sql-products", **contract), ctx)
    assert any("Expected Output" in err for err in bad.hard_errors)

    clean = (
        "Bảng `products` gồm các cột `id`, `product_name` và `price`. "
        "Hãy viết truy vấn SQL lấy `product_name` và `price` của các sản phẩm có `price > 100`, "
        "sắp xếp giảm dần theo `price`."
    )
    good = validate_question(Question(text=clean, evidence_scope="sql-products", **contract), ctx)
    assert good.all_errors == []
