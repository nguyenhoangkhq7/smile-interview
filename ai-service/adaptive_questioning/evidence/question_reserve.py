"""Offline question material for calibrated interview turns."""
import hashlib
import re

from .code_runner import CodingSpec, CodingTestCase
from .coding_language_policy import available_coding_languages
from .models import Action, Mode, Question
from .question_validation import required_framing, validate_question
from .reserve_tasks import bounded_design, bounded_diagnostics, compiled_sum


def _case(data: str, expected: str) -> CodingTestCase:
    return CodingTestCase(input_data=data, expected_output=expected)


def _javascript(advanced: bool) -> tuple[str, CodingSpec]:
    text = (
        "Hàm async collect nhận mảng mã hồ sơ nguyên không âm và trả về một Promise. "
        "Mỗi mã dương được tải bằng Promise.resolve với chính mã đó. "
    )
    if advanced:
        text += (
            "Riêng mã 0 tạo Promise bị từ chối. Hãy trả mảng theo thứ tự đầu vào, thay từng lỗi bằng null "
            "mà vẫn giữ các mã tải thành công?"
        )
        body = "return Promise.all(ids.map(x => x === 0 ? Promise.reject(0).catch(() => null) : Promise.resolve(x)));"
        hidden = _case("[0,7,0,7]", "[null,7,null,7]")
    else:
        text += "Mã 0 cũng tải thành công. Hãy trả về mảng mã đã tải theo thứ tự đầu vào, giữ cả các mã trùng?"
        body = "return Promise.all(ids.map(x => Promise.resolve(x)));"
        hidden = _case("[7,4,7]", "[7,4,7]")
    signature = "async function collect(ids) {"
    return text, CodingSpec(
        language="javascript",
        entry_point="collect",
        starter_code=signature + "\n}",
        reference_solution=signature + body + "}",
        sample_tests=[_case("[2,1]", "[2,1]")],
        hidden_tests=[hidden, _case("[]", "[]")],
    )


def _python(advanced: bool) -> tuple[str, CodingSpec]:
    text = "Hãy viết hàm counts nhận danh sách tên trang dạng chuỗi, trả dictionary đếm lượt theo tên trang."
    normalize = ""
    if advanced:
        text += " Bỏ khoảng trắng hai đầu, chuyển về chữ thường bằng lower và bỏ qua tên rỗng sau chuẩn hóa?"
        normalize = "        p = p.strip().lower()\n        if not p:\n            continue\n"
    else:
        text = text[:-1] + "?"
    body = "def counts(pages):\n    result = {}\n    for p in pages:\n" + normalize
    return text, CodingSpec(
        language="python",
        entry_point="counts",
        starter_code="def counts(pages):\n    pass",
        reference_solution=body + "        result[p] = result.get(p, 0) + 1\n    return result",
        sample_tests=[_case('["a","a"]', '{"a":2}')],
        hidden_tests=[
            _case('[" B ","b"," "]', '{"b":2}' if advanced else '{" B ":1,"b":1," ":1}'),
            _case("[]", "{}"),
        ],
    )


def _sql(advanced: bool) -> tuple[str, CodingSpec]:
    text = "Với orders(id) và payments(order_id, amount), hãy viết truy vấn JOIN trả mã đơn và tổng tiền theo mã tăng dần. "
    text += "Giữ cả đơn chưa thanh toán với tổng bằng 0?" if advanced else "Chỉ lấy đơn có thanh toán?"
    join = "LEFT JOIN" if advanced else "JOIN"
    return text, CodingSpec(
        language="sql",
        starter_code="-- SQL",
        setup_sql="CREATE TABLE orders(id INTEGER PRIMARY KEY); CREATE TABLE payments(order_id INTEGER, amount INTEGER NOT NULL);",
        reference_solution=f"SELECT id, COALESCE(SUM(amount),0) FROM orders {join} payments ON id=order_id GROUP BY id ORDER BY id",
        sample_tests=[_case("INSERT INTO orders VALUES(1); INSERT INTO payments VALUES(1,4);", "[[1,4]]")],
        hidden_tests=[
            _case(
                "INSERT INTO orders VALUES(2),(1); INSERT INTO payments VALUES(2,3),(2,5);",
                "[[1,0],[2,8]]" if advanced else "[[2,8]]",
            ),
        ],
    )


_CODING = {"python": _python, "sql": _sql, "javascript": _javascript}
for _language in ("java", "cpp", "go"):
    _CODING[_language] = lambda advanced, language=_language: compiled_sum(language, advanced)


def _clean_phrase(raw: str, *, max_words: int = 24) -> str:
    cleaned = re.sub(r"[`*_#?]+", " ", raw or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,:;-")
    words = cleaned.split()
    if len(words) > max_words:
        cleaned = " ".join(words[:max_words]).rstrip(" .,:;-")
    return cleaned


def _skill_label(skill_id: str) -> str:
    return re.sub(r"[_-]+", " ", (skill_id or "kỹ năng này").strip()).strip()


_CASES = (
    "Sau khi lượng truy cập tăng gấp đôi, thời gian phản hồi tăng từ 200 ms lên 2 giây.",
    "Hai tiến trình cùng cập nhật một bản ghi và một thay đổi bị mất.",
    "Sau mỗi lần triển khai, một phần người dùng vẫn nhận dữ liệu cũ trong 10 phút.",
    "Một thao tác bị gửi lại sau khi mất kết nối và tạo hai bản ghi giống nhau.",
    "Một nút trong cụm ngừng phản hồi và hàng đợi tăng từ 10 lên 500 tác vụ.",
    "Một lô dữ liệu có 3 bản ghi lỗi trong 100 bản ghi và cả lô bị hủy.",
)


def _seen(text: str, prior_seen: set[str] | None) -> bool:
    return " ".join(text.casefold().split()) in (prior_seen or ())


def deterministic_fallback_question(
    context: dict,
    *,
    prior_seen: set[str] | None = None,
    skill_name: str = "",
) -> Question:
    """Build a valid, JD-grounded Vietnamese question for ANY calibrated turn without calling an LLM."""
    contract = context["required_question_contract"]
    objective = context["objective"]
    criterion = objective["criteria"][0]
    depth: int = contract["depth"]
    difficulty: int = contract["difficulty"]
    mode = Mode(contract["mode"]) if not isinstance(contract["mode"], Mode) else contract["mode"]
    action = context.get("action", Action.INITIAL)
    interaction = context.get("interaction_mode", "TEXT")
    skill = skill_name or _skill_label(objective.get("skill_id", ""))
    jd_excerpt, _ = required_framing(context)

    lang = context.get("coding_language")
    if (
        context.get("require_coding_spec")
        and mode == Mode.CODING
        and interaction == "TEXT"
        and lang in _CODING
        and lang in available_coding_languages()
    ):
        text, spec = _CODING[lang](difficulty >= 2)
        prefix = f"Theo yêu cầu JD về {skill}: " if jd_excerpt else ""
        scope = contract.get("evidence_scope") or f"fallback-{lang}-L{depth}-D{difficulty}"
        candidate = Question(
            text=prefix + text,
            evidence_scope=scope,
            coding_spec=spec,
            requires_code=True,
            mode=mode,
            depth=depth,
            difficulty=difficulty,
            criterion_ids=contract["criterion_ids"],
            evidence_role=contract["evidence_role"],
            variant_id=contract["variant_id"],
        )
        candidate._local_reserve = True
        if not _seen(candidate.text, prior_seen) and not validate_question(candidate, context).hard_errors:
            return candidate

    claim = (objective.get("claim") or "").strip()
    raw_focus = claim if claim and claim in jd_excerpt else skill
    max_focus_words = 16 if interaction == "VOICE" else 28
    focus = _clean_phrase(raw_focus, max_words=max_focus_words) or skill
    cue = "trong phạm vi đã nêu"
    prefix = "Theo yêu cầu trong JD, " if jd_excerpt and action != Action.CLARIFY else ""

    if mode == Mode.BEHAVIORAL:
        text = (
            f"Hãy chia sẻ một tình huống thực tế từ công việc, thực tập hoặc dự án của bạn "
            f"liên quan đến {focus}, nêu rõ hành động bạn đã thực hiện và kết quả đạt được?"
        )
    elif action == Action.CLARIFY:
        text = f"Trong tình huống vừa trao đổi về {focus}, bạn hãy làm rõ cụ thể hơn bước xử lý và căn cứ cho lựa chọn của mình?"
    elif depth == 1:
        text = f"{prefix}hãy giải thích cơ chế hoạt động và điều kiện áp dụng cốt lõi liên quan đến {focus} {cue}?"
    elif depth == 2:
        verb = (
            "viết đoạn xử lý hoặc nêu kết quả cụ thể"
            if (mode == Mode.CODING and interaction == "TEXT")
            else "nêu rõ cách áp dụng và kết quả cụ thể"
        )
        text = f"{prefix}hãy {verb} cho tình huống thực tế liên quan đến {focus} {cue}?"
    elif depth == 3:
        examples = bounded_diagnostics(skill)
        index = int.from_bytes(hashlib.sha256(str(criterion.get("criterion_id", "")).encode()).digest()[:2], "big")
        ordered = examples[index % len(examples):] + examples[:index % len(examples)]
        text = prefix + next((case for case in ordered if not _seen(prefix + case, prior_seen)), ordered[0])
    else:
        text = prefix + bounded_design(skill, focus, difficulty)

    if action != Action.CLARIFY and _seen(text, prior_seen):
        for case in _CASES:
            if mode == Mode.BEHAVIORAL:
                proposed = f"{case} Bạn từng gặp tình huống tương tự nào liên quan đến {skill}, đã làm gì và kết quả ra sao?"
            elif mode == Mode.CODING and interaction == "TEXT":
                proposed = f"{case} Hãy viết một đoạn mã {lang or ''} minh họa cách xử lý tình huống này với {skill} và nêu giả định đầu vào?"
            elif depth == 4:
                proposed = f"{case} Bạn sẽ thiết kế giải pháp với {focus} như thế nào nếu không thể tăng chi phí hạ tầng?"
            elif depth == 3:
                proposed = f"{case} Với {focus}, bạn sẽ dùng dữ liệu nào để kiểm chứng nguyên nhân và loại trừ giả thuyết khác?"
            else:
                proposed = f"{case} Bạn có thể giải thích cách áp dụng {focus} trong tình huống này và kết quả mong đợi?"
            if not _seen(proposed, prior_seen):
                text = proposed
                break

    if interaction == "VOICE":
        words = text.split()
        if len(words) > 75:
            text = " ".join(words[:74]).rstrip(" .,:;?") + "?"

    digest = hashlib.sha1(f"{objective.get('skill_id')}:{criterion.get('criterion_id')}:{text}".encode("utf-8")).hexdigest()[:8]
    scope = contract.get("evidence_scope") or f"fallback-{objective.get('skill_id', 'skill')}-L{depth}-D{difficulty}-{digest}"
    question = Question(
        text=text,
        evidence_scope=scope,
        requires_code=(mode == Mode.CODING and interaction == "TEXT"),
        coding_spec=None,
        mode=mode,
        depth=depth,
        difficulty=difficulty,
        criterion_ids=contract["criterion_ids"],
        evidence_role=contract["evidence_role"],
        variant_id=contract["variant_id"],
    )
    question._local_reserve = True
    return question
