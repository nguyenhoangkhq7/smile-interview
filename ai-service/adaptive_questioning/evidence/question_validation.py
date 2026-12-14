"""Conservative checks for source framing, single-task questions and missing problem data."""
from dataclasses import dataclass
import re
from difflib import SequenceMatcher
from .clarification_preparation import contains_term
from .coding_intent import requests_code
from .models import Action, Mode, Question


VOICE_MAX_WORDS = 90
VOICE_SOFT_MAX_WORDS = 120
VOICE_FRAMING_WORD_ALLOWANCE = 15
MAX_QUOTED_JD_WORDS = 40
_MISSING_JD_FRAMING = "Add a brief link to a specific fact in the JD excerpt before the task."
_MISSING_CV_FRAMING = "Briefly link the task to a relevant fact from the candidate's CV excerpt before asking."
_DATABASE = r"(?:PostgreSQL|MySQL|SQL Server|Oracle|database|cơ sở dữ liệu)"
_DATABASE_PERMISSION = re.compile(
    rf"\b(?:quyền|privileges?|permissions?)\s+(?:(?:S3|IAM)\s+(?:và|and)\s+)?(?:trên\s+|cho\s+)?{_DATABASE}\b"
    rf"|\b{_DATABASE}\s+(?:privileges?|permissions?|grants?)\b|\bGRANT\s+(?:INSERT|UPDATE|SELECT|DELETE)\b",
    re.I,
)


@dataclass(frozen=True)
class ValidationOutcome:
    hard_errors: list[str]
    soft_errors: list[str]
    missing_code: bool = False

    @property
    def all_errors(self) -> list[str]:
        return [*self.hard_errors, *self.soft_errors]
_DIRECTIVE = r"(?:hãy|(?:bạn|em)\s+(?:sẽ|cần)|please)"
_TASK_VERB = (r"(?:phân tích|chẩn đoán|xác định|chỉ ra|nêu|liệt kê|xác minh|giải thích|mô tả|trình bày|đề xuất|viết|triển khai|"
              r"thiết kế|sửa|so sánh|kiểm thử|analy[sz]e|diagnose|identify|explain|describe|propose|"
              r"write|implement|design|fix|compare|test)")
_SECOND_WORK_PRODUCT = (
    r"(?:đề xuất|viết|triển khai|thiết kế|sửa|"
    r"so sánh(?!\s+(?:đánh đổi|chi phí|ưu\s*nhược|độ trễ|trade[- ]?offs?))|"
    r"kiểm thử|propose|write|implement|design|fix|"
    r"compare(?!\s+(?:the\s+)?trade[- ]?offs?)|test)"
)
_COMBINED_REQUESTS = re.compile(
    rf"\b{_DIRECTIVE}\s+{_TASK_VERB}\b[^.!?;]*?\b(?:và|rồi|sau đó|and|then)\s+"
    rf"(?:{_DIRECTIVE}\s+)?{_SECOND_WORK_PRODUCT}\b", re.IGNORECASE,
)
_EXTRA_CHANGE_REQUEST = re.compile(
    r"\b(?:gì|nào|ra sao|thế nào)\b[^?!.]*\b(?:và|rồi|đồng thời)\s+(?:(?:bạn|em)\s+)?"
    r"(?:(?:có(?:\s+cần)?|sẽ|cần)\s+(?:đổi|sửa|thay đổi|cập nhật)\b|"
    r"(?:sẽ\s+)?(?:chọn|viết)\b|(?:mệnh đề|biểu thức)\s+nào\b)",
    re.IGNORECASE,
)
_LABELED_CHOICES = re.compile(r"\(A\).+\(B\)|(?:^|\n)\s*A[.)].+\n\s*B[.)]", re.IGNORECASE | re.DOTALL)
_NATIVE_UI = {
    "iOS": re.compile(r"\b(?:ios|swiftui|uikit|objective-c)\b", re.IGNORECASE),
    "Android": re.compile(r"\b(?:android|jetpack compose|recyclerview)\b", re.IGNORECASE),
}
_CODE_REFERENCE = re.compile(
    r"\b(?:(?:đoạn\s+)?(?:mã(?:\s+nguồn)?|code)|đoạn\s+sql)\s+"
    r"(?:[a-z][a-z0-9+#.-]*\s+)?"
    r"(?:sau\b(?!\s+(?:khi|đó|mỗi)\b)|dưới\s+đây\b|(?:(?:ở|bên)\s+)?trên\b|(?:ở|bên)\s+dưới\b)"
    r"|\b(?:the\s+following\s+(?:code|snippet)|(?:code|snippet)\s+(?:below|above))\b",
    re.IGNORECASE,
)
_CODE_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n(.*?)^ {0,3}\1[ \t]*\r?$", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"(?<!`)(`+)([^`\n]+)\1(?!`)")
_PREVIOUS_CODE_REFERENCE = re.compile(
    r"\b(?:(?:đoạn )?(?:mã(?: nguồn)?|code|sql)\s+(?:(?:ở|bên)\s+)?trên|"
    r"(?:code|snippet|query) above)\b", re.IGNORECASE,
)
_ASYNC_RESPONSE_CASE = re.compile(r"bất đồng bộ|phản hồi cũ|kết quả cũ|\basync\w*\b", re.IGNORECASE)
_KEYWORD_INPUT = re.compile(r"từ khóa|\bkeyword\b", re.IGNORECASE)
_SELECTED_INPUT = re.compile(r"bỏ chọn|lựa chọn|bộ lọc|\bselection\b", re.IGNORECASE)
_REQUEST_GUARD = re.compile(r"AbortController|\.abort\s*\(|\.cancel\s*\(", re.IGNORECASE)
_BOUNDARY_TESTING = re.compile(r"giá trị biên|kiểm thử biên|boundary (?:value|test)", re.IGNORECASE)
_BOUNDARY_VALUES_REQUEST = re.compile(
    r"\b(?:những|các)\s+(?:giá trị|đầu vào|ca kiểm thử)\b[^?!.]*\bnào\b", re.IGNORECASE,
)
_ONE_BOUNDARY = re.compile(r"\b(?:cận|biên|đầu)\s+(?:dưới|trên)\b", re.IGNORECASE)
_INTEGER_INTERVAL = re.compile(r"(?:từ|from)\s+(-?\d+)\s+(?:đến|to)\s+(-?\d+)(?!\d|[.,]\d)", re.IGNORECASE)
_DISCRETE_QUANTITY = re.compile(r"\bsố nguyên\b|\bsố lượng\b|\btuổi\b|\binteger\b", re.IGNORECASE)
_AUTHOR_CODE_REQUEST = re.compile(
    r"\b(?:hãy|(?:bạn|em)(?:\s+(?:sẽ|cần|hãy|có thể))?)\s+(?:tự\s+)?"
    r"(?:viết|cài đặt|triển khai|lập trình)\b",
    re.IGNORECASE,
)
_OUTER_JOIN = re.compile(r"\b(?:left|right|full)(?:\s+outer)?\s+join\b", re.IGNORECASE)
_WORKED_CODE = re.compile(
    r"(?im)^[ \t]*(?:select\b.+\bfrom\b|(?:async\s+)?def\s+\w+\s*\(|"
    r"[\w.]+(?:\[[^\n\]]+\])?\s*=(?!=)\s*.*(?:\w+\s*\(|\s[+*/%-]\s))"
)
_DESIGN_LABEL_REQUEST = re.compile(r"\b(?:ở đâu|nơi nào|gắn\s+(?:\w+\s+){0,4}(?:cái|điều) gì)\b", re.IGNORECASE)
_DESIGN_REASONING_REQUEST = re.compile(
    r"\b(?:thế nào|như thế nào|ra sao|vì sao|tại sao|bằng cách nào|cách gì|cơ chế|"
    r"miêu tả|mô tả|giải thích|đánh đổi|luồng|làm sao|trình bày|triển khai)\b",
    re.IGNORECASE,
)
_CLARIFICATION_REPEAT_THRESHOLD = 0.78
_MIN_WORDS_FOR_REPEAT_COMPARISON = 10
_JD_REFERENCE = re.compile(
    r"\b(?:JD|mô\s+tả\s+công\s+việc|yêu\s+cầu\s+công\s+việc|vị\s+trí\s+(?:này|ứng\s+tuyển))\b",
    re.IGNORECASE,
)
_CV_REFERENCE = re.compile(
    r"\b(?:CV|hồ\s+sơ|phần\s+giới\s+thiệu|bạn\s+vừa\s+(?:chia\s+sẻ|nhắc|nêu))\b",
    re.IGNORECASE,
)
_JD_ALTERNATIVE = r"\b(?:hoặc|or)\b"
_OPTION_WORDING = re.compile(r"\b(?:hoặc|or|một\s+trong|một\s+lựa\s+chọn)\b", re.IGNORECASE)
_REQUIREMENT_CLAIM = re.compile(r"\b(?:yêu\s+cầu|đòi\s+hỏi|bắt\s+buộc|cần|phải|requires?)\b", re.IGNORECASE)
_CODE_LINE = re.compile(
    r"^[ \t]*(?:(?:async[ \t]+)?(?:def|function)[ \t]+\w+[ \t]*\("
    r"|(?:return|raise|select|update|insert into|delete from)[ \t]+\S"
    r"|(?:(?:const|let|var)[ \t]+)?[\w.]+(?:\[[^\]\n]+\])?[ \t]*=(?!=)[ \t]*\S"
    r"|(?:if|for|while)[ \t]+(?:\(|[^\n]+:[ \t]*$))", re.IGNORECASE | re.MULTILINE,
)
_HARNESS_LEAK = re.compile(
    r"(?im)(?:^|\b)(?:expected\s+output\s*:|reference\s+solution\s*:|entry\s*point\s*:|"
    r"hidden_tests\b|sample_tests\b|setup_sql\b|--\s*(?:setup|entry\s*point)\b)",
)
_EMPTY_CODE_LINE = re.compile(r"\s*(?:\.{3}|…|(?:#|//|--).*|\[?(?:todo|code here|đoạn mã)\]?)?\s*", re.IGNORECASE)


def has_code_block(text: str) -> bool:
    return any(
        not _EMPTY_CODE_LINE.fullmatch(line)
        for _, block in _CODE_FENCE.findall(text)
        for line in block.splitlines()
    )


_OPENING_REFERENCE = re.compile(
    r"\b(?:lớp|hàm|phương thức|class|function)\s+`?\w+`?\s+(?:(?:ở|bên)\s+)?(?:trên|dưới đây)\b"
    r"|\b(?:dựa (?:trên|vào)|căn cứ vào)\s+(?:đoạn mã|đoạn code)\b"
    r"|\bvới đoạn (?:mã|code) (?:dùng|sử dụng) [^.!?\n]+,\s*(?:mong đợi|kỳ vọng)\b",
    re.IGNORECASE,
)


def _missing_referenced_code(text: str, *, opening: bool = False) -> bool:
    prose = _CODE_FENCE.sub("", text)
    plain_text = _INLINE_CODE.sub("", prose)
    if has_code_block(text) or not (_CODE_REFERENCE.search(plain_text) or opening and _OPENING_REFERENCE.search(prose)):
        return False
    return not (
        _CODE_LINE.search(plain_text) or any(_CODE_LINE.search(code) for _, code in _INLINE_CODE.findall(prose))
    )


def include_previous_diagnostic_code(question: Question, context: dict[str, object]) -> Question:
    if (context.get("action") not in {Action.CLARIFY, Action.EASIER} or question.mode != Mode.DEBUGGING
            or context.get("interaction_mode") != "TEXT" or has_code_block(question.text)
            or not _PREVIOUS_CODE_REFERENCE.search(_INLINE_CODE.sub("", question.text))):
        return question
    previous, _ = _previous_question_and_answer(context)
    blocks = list(_CODE_FENCE.finditer(previous))
    if len(blocks) != 1 or not has_code_block(previous):
        return question
    return question.model_copy(update={"text": f"{blocks[0].group().rstrip()}\n\n{question.text}"})


def scoped_diagnostic_question(context: dict[str, object]) -> Question | None:
    contract = context["required_question_contract"]
    action = context["action"]
    previous, _ = _previous_question_and_answer(context)
    draft = _draft_recovery_probe(context)
    if draft:
        text, scope = draft
    elif _can_trace_async_response(context, previous):
        text, scope = _async_response_task(action, contract, previous)
    else:
        boundary = _boundary_probe(context, previous)
        if boundary is None:
            return None
        text, scope = boundary
    question = Question(text=text, mode=contract["mode"], depth=contract["depth"],
                        criterion_ids=contract["criterion_ids"], evidence_scope=scope)
    return include_previous_diagnostic_code(question, context)


def scoped_async_filter_opening(context: dict[str, object]) -> Question | None:
    contract = context["required_question_contract"]
    if (not context.get("async_filter_diagnosis_opening") or context["action"] != Action.INITIAL
            or context["interaction_mode"] != "TEXT" or contract["depth"] != 3):
        return None
    text = (
        "JD yêu cầu chẩn đoán bộ lọc hiển thị mục đã bỏ chọn. Giả sử mỗi lần đổi lựa chọn, "
        "giao diện gọi hàm dưới đây; API chỉ trả những mục có mã trong danh sách được gửi. "
        "Sau khi bỏ chọn một mục, mục đó phải biến mất, nhưng đôi lúc nó xuất hiện lại.\n\n"
        "```javascript\n"
        "async function onSelectionChange(selectedIds) {\n"
        "  const response = await fetch('/api/items?ids=' + selectedIds.join(','));\n"
        "  const items = await response.json();\n"
        "  render(items);\n"
        "}\n"
        "```\n\n"
        "Vì sao đoạn mã trên có thể làm mục vừa bỏ chọn xuất hiện lại?"
    )
    question = Question(text=text, mode=Mode.DEBUGGING, depth=3, criterion_ids=contract["criterion_ids"],
                        evidence_scope="async-filter-render")
    return add_missing_source_framing(question, context, validate_question(question, context))


def _draft_recovery_probe(context: dict[str, object]) -> tuple[str, str] | None:
    if context["interaction_mode"] != "TEXT" or not context.get("open_draft_recovery_design"):
        return None
    criteria = context["objective"].get("criteria", [])
    if len(criteria) != 1 or not criteria[0].get("at_target", "").startswith("Mô tả đường ghi và lấy lại đúng bản nháp"):
        return None
    contract = context["required_question_contract"]
    if context["action"] == Action.CLARIFY and contract["depth"] == 4:
        return (
            "Ở bước khôi phục trên thiết bị thứ hai, cơ chế của bạn sẽ xác định và tải đúng phiên bản "
            "bản nháp gần nhất như thế nào nếu phiên làm việc trên thiết bị đầu tiên đã đóng?",
            contract["evidence_scope"],
        )
    if context["action"] == Action.EASIER and contract["depth"] == 3:
        return (
            "Giả sử người dùng có hai bản nháp cho cùng một loại biểu mẫu. Khi mở lại trên thiết bị thứ hai, "
            "bạn sẽ dùng thông tin nào để phân biệt đúng bản nháp cần mở và vì sao?",
            "cross-device-draft-selection",
        )
    return None


def _boundary_probe(context: dict[str, object], previous: str) -> tuple[str, str] | None:
    contract = context["required_question_contract"]
    if (contract["mode"] != Mode.TECHNICAL_EXPLANATION or context["action"] != Action.CLARIFY
            or contract["depth"] != 2 or not _BOUNDARY_TESTING.search(context["objective"].get("claim", ""))):
        return None
    interval = _INTEGER_INTERVAL.search(previous)
    if not interval or not _DISCRETE_QUANTITY.search(previous):
        return None
    low, high = interval.groups()
    return (
        f"Với khoảng hợp lệ từ {low} đến {high}, bạn chọn đầu vào nào ngay ngoài cận dưới "
        "để kiểm tra việc từ chối ở cận đó?",
        contract["evidence_scope"],
    )


def _can_trace_async_response(context: dict[str, object], previous: str) -> bool:
    if (not context.get("diagnosis_only") or context["interaction_mode"] != "TEXT"
            or context["action"] not in {Action.CLARIFY, Action.EASIER}):
        return False
    code = _CODE_FENCE.findall(previous)
    task = context["objective"]["claim"]
    return bool(len(code) == 1 and ("fetch(" in code[0][1] or "fetch (" in code[0][1])
                and not _REQUEST_GUARD.search(code[0][1]) and _ASYNC_RESPONSE_CASE.search(task)
                and (_KEYWORD_INPUT.search(previous) or _SELECTED_INPUT.search(previous)))


def _async_response_task(action: Action, contract: dict[str, object], previous: str) -> tuple[str, str]:
    change = "đổi từ khóa" if _KEYWORD_INPUT.search(previous) else "đổi lựa chọn"
    if action == Action.CLARIFY:
        return (
            f"Trong đoạn mã ở trên, người dùng {change} khi yêu cầu đầu còn chờ. Nếu yêu cầu mới trả về trước, "
            "thao tác nào trong mã quyết định dữ liệu được hiển thị khi yêu cầu đầu trả về cuối cùng?",
            contract["evidence_scope"],
        )
    return (
        f"Xét đoạn mã ở trên: người dùng {change} khi yêu cầu đầu còn chờ, yêu cầu mới trả về trước, "
        "rồi yêu cầu đầu mới trả về. Sau cả hai phản hồi, giao diện sẽ hiển thị kết quả của yêu cầu nào?",
        "async-completion-order",
    )


def single_question(text: str) -> bool:
    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", text))
    prose = re.sub(r"https?://[^\s<>]+", "", prose)
    prose = re.sub(r'''(["'])[^\s"']*\1''', "", prose)
    if prose.count("?") > 1:
        return False
    if _COMBINED_REQUESTS.search(prose) or _EXTRA_CHANGE_REQUEST.search(prose):
        return False
    if re.search(r"\b(?:hãy|bạn hãy)\b.+?[.!;]\s*(?:sau đó|tiếp theo),?\s*(?:bạn\s+)?hãy\b",
                 prose, re.IGNORECASE | re.DOTALL):
        return False
    items = re.findall(r"^\s*(?:\d+[.)]|[-*])\s+(.+)$", prose, re.MULTILINE)
    return sum(_response_request(item) for item in items) < 2


def first_question(text: str) -> str | None:
    """Offer a single complete first task to the normal validators and alignment reviewer."""
    if "`" in text or "~" in text or text.count("?") != 2:
        return None
    first, _, rest = text.partition("?")
    if not rest.strip() or len(first.split()) < 5 or not rest.lstrip()[0].isupper():
        return None
    return first.strip() + "?"


def _response_request(item: str) -> bool:
    command = r"(?:hãy|bạn|viết|giải thích|mô tả|nêu|trình bày|write|explain|describe|review)\b"
    if re.match(command, item, re.IGNORECASE):
        return True
    conditional = re.match(r"(?:sau khi|nếu|after|if)\b", item, re.IGNORECASE)
    return bool(conditional and re.search(command, item, re.IGNORECASE))


def required_framing(context: dict[str, object]) -> tuple[str, bool]:
    """Return the verified JD excerpt and whether a CV lead-in is required for this turn."""
    verification = context.get("verification_context")
    if not isinstance(verification, dict) or context.get("history"):
        return "", False
    jd_excerpt = verification.get("jd_excerpt")
    use_cv = bool(verification.get("detail_to_verify") and context.get("cv_evidence"))
    return jd_excerpt if isinstance(jd_excerpt, str) else "", use_cv


def ground_foundation_question(question: Question, context: dict[str, object]) -> Question:
    """Use a source-locked task for an explicit foundation threshold, retaining the CV setting."""
    if (context.get("history") or context.get("action") != Action.INITIAL
            or question.mode != Mode.TECHNICAL_EXPLANATION or question.depth != 1):
        return question
    jd, use_cv = required_framing(context)
    choice = re.fullmatch(
        r"\s*(?:có|nắm(?: được)?) kiến thức cơ bản về (?P<topic>[\w .+#/-]{1,70}?)"
        r" hoặc (?:đã )?tìm hiểu (?:về )?cách (?P<application>[^.!?;]{3,180})[.]?\s*", jd, re.I)
    if choice:
        topic, application = choice.group("topic", "application")
        lead = f"JD chấp nhận hai cách thể hiện kiến thức về {topic}."
        task = f"Bạn hãy chọn giải thích một khái niệm cơ bản về {topic} hoặc mô tả cách {application}."
    else:
        criterion = next(iter(context.get("objective", {}).get("criteria", [])), {})
        target = criterion.get("at_target", "")
        bare = re.fullmatch(r"Giải thích đúng một khái niệm cơ bản về (.+) hoặc nêu đúng mục đích của nó\.", target)
        steps = re.fullmatch(r"Giải thích được vai trò của (.+?) và mô tả được các bước (.+)\.", target)
        if not jd or not (bare or steps):
            return question
        topic = (bare or steps).group(1)
        lead = f"JD yêu cầu kiến thức về {topic}."
        task = (f"Bạn hãy mô tả các bước {steps.group(2)} và vai trò của {topic} trong quy trình đó."
                if steps else f"Bạn hãy chọn một khái niệm cơ bản về {topic} và giải thích tác dụng của nó.")
    framing = [lead]
    if use_cv:
        # Preserve the generator's sourced CV statement. It still goes through alignment review.
        cv_fact = next((s for s in re.split(r"(?<=[.!?])\s+", question.text.strip())
                        if _CV_REFERENCE.search(s) and s.endswith(".") and not _JD_REFERENCE.search(s)), None)
        if cv_fact:
            framing.append(cv_fact)
        elif project := context["verification_context"].get("project"):
            quote = " ".join(context["cv_evidence"][0].split())
            if len(quote) <= 260 and not re.search(r"https?://|[<>\x00-\x1f]", quote):
                framing.append(f"Trong CV, bạn mô tả công việc ở {project} bằng cụm “{quote.rstrip('.')}”.")
    if len(framing) > 1 and context["verification_context"].get("project"):
        task = "Trong bối cảnh giả định của dự án này, " + task[0].lower() + task[1:]
    framing.append(task)
    return question.model_copy(update={"text": " ".join(framing), "evidence_scope": f"foundation-{topic}"})


def _grounding_errors(text: str, context: dict[str, object]) -> list[str]:
    jd_excerpt, use_cv = required_framing(context)
    if not jd_excerpt and not use_cv:
        return []
    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", text))
    sentences = re.split(r"(?<=[.!?])\s+|\n+", prose.strip())
    framing = [sentence for sentence in sentences[:-1] if not sentence.rstrip().endswith("?")]
    if "difficulty" in context.get("required_question_contract", {}):
        # A short, explicitly separated source prefix can share a sentence with the task.
        prefix = re.match(r"^([^.!?\n:]{1,100}):\s+\S", prose.strip())
        if prefix and _JD_REFERENCE.search(prefix[1]):
            framing.append(prefix[1])
    errors = []
    if jd_excerpt:
        objective = context.get("objective")
        skill_id = objective.get("skill_id", "") if isinstance(objective, dict) else ""
        errors.extend(_jd_grounding_errors(jd_excerpt, framing, skill_id))
    if use_cv and not any(_CV_REFERENCE.search(sentence) for sentence in framing):
        errors.append(_MISSING_CV_FRAMING)
    project = context.get("verification_context", {}).get("project")
    if use_cv and project and project.casefold() not in text.casefold():
        errors.append("Use the verified project name and link its quoted contribution to this task.")
    if use_cv:
        excerpt = " ".join(context["cv_evidence"])
        consumes = re.search(r"\b(?:consum\w*|call(?:ed|ing)?|gọi|sử dụng)\s+(?:REST(?:ful)?\s+)?APIs?\b", excerpt, re.I)
        authors = r"(?:build|built|develop\w*|implement\w*|author\w*|(?:xây\s+)?dựng|phát triển|triển khai|viết|tạo)\s+(?:(?:một|các|a|an|the|backend)\s+)?(?:REST(?:ful)?\s+)?APIs?\b"
        if consumes and not re.search(authors, excerpt, re.I) and any(
            _CV_REFERENCE.search(sentence) and re.search(authors, sentence, re.I) for sentence in framing
        ):
            errors.append("The CV says the project consumed an API. Attribute only that action; keep implementing an API hypothetical.")
    return errors


def _jd_grounding_errors(jd_excerpt: str, framing: list[str], skill_id: str) -> list[str]:
    references = [(sentence, match) for sentence in framing if (match := _JD_REFERENCE.search(sentence))]
    if not references:
        return [_MISSING_JD_FRAMING]
    skill = rf"(?<!\w){re.escape(skill_id)}(?!\w)"
    alternative = rf"{skill}\s+{_JD_ALTERNATIVE}|{_JD_ALTERNATIVE}\s+{skill}"
    if skill_id and re.search(alternative, jd_excerpt, re.IGNORECASE) and any(
        _REQUIREMENT_CLAIM.search(sentence[match.end():]) and not _OPTION_WORDING.search(sentence)
        for sentence, match in references
    ):
        return ["Preserve the alternatives in the JD, or introduce the selected skill as one option."]
    return []


def add_missing_source_framing(question: Question, context: dict[str, object], outcome: ValidationOutcome) -> Question:
    if outcome.hard_errors:
        return question
    excerpt, use_cv = required_framing(context)
    sources = []
    if _MISSING_JD_FRAMING in outcome.soft_errors:
        sources.append(("JD", excerpt))
    if use_cv and _MISSING_CV_FRAMING in outcome.soft_errors and not _CV_REFERENCE.search(question.text):
        sources.append(("CV", context["cv_evidence"][0]))
    prefixes = []
    for label, source in sources:
        quote = " ".join(source.split())
        if quote and len(quote.split()) <= MAX_QUOTED_JD_WORDS and len(quote) <= 300 and not re.search(
            r"[`~<>?\[\]]|https?://", quote,
        ):
            prefixes.append(f'{label} có ghi “{quote.rstrip(".")}”.')
    if not prefixes:
        return question
    text = " ".join(prefixes) + "\n\n" + question.text
    if context.get("interaction_mode") == "VOICE" and len(text.split()) > voice_word_limits(context)[0]:
        return question
    return question.model_copy(update={"text": text})


def voice_word_limits(context: dict[str, object] | None = None) -> tuple[int, int]:
    """Return (soft_limit, hard_limit) for whitespace-separated Vietnamese tokens in VOICE mode."""
    if not isinstance(context, dict):
        return VOICE_MAX_WORDS, VOICE_SOFT_MAX_WORDS
    jd_excerpt, use_cv = required_framing(context)
    bonus = (
        (VOICE_FRAMING_WORD_ALLOWANCE if jd_excerpt else 0)
        + (VOICE_FRAMING_WORD_ALLOWANCE if use_cv else 0)
    )
    return VOICE_MAX_WORDS + bonus, VOICE_SOFT_MAX_WORDS + bonus


def question_form_errors(
    text: str,
    interaction_mode: str | None,
    *,
    voice_max_words: int = VOICE_MAX_WORDS,
) -> dict[str, str]:
    errors = {}
    if not single_question(text):
        errors["MULTIPLE_TASKS"] = "Ask exactly ONE response task; remove independent subquestions or numbered requests"
    if _missing_referenced_code(text):
        errors["MISSING_CODE"] = ("The question refers to a missing code snippet. Include the actual code inline in a Markdown "
                                  "code block for TEXT, or describe its exact behavior and inputs aloud for VOICE without "
                                  "referring to an absent snippet.")
    if re.search(r"\b(?:hãy|bạn cần)\s+(?:thử\s+)?(?:dùng|sử dụng|mở|truy cập)\s+ChatGPT\b",
                 text, re.IGNORECASE):
        errors["EXTERNAL_TOOL"] = "Provide any needed AI output in the question and ask one task answerable directly here"
    if _HARNESS_LEAK.search(text):
        errors["HARNESS_LEAK"] = (
            "Do not put raw sandbox/test-harness blocks ('-- Setup', '-- Entry Point', 'Expected Output:', "
            "'Reference Solution', or raw INSERT seed/test JSON) inside question.text. Keep question.text "
            "clean natural Vietnamese naming the table/columns or function signature; put DDL, seed rows, "
            "starter_code, and sample/hidden tests strictly inside coding_spec."
        )
    if interaction_mode == "VOICE" and len(text.split()) > voice_max_words:
        errors["LONG_VOICE_QUESTION"] = (
            f"VOICE question must use at most {voice_max_words} whitespace-separated words including scenario; "
            "rewrite concisely with ONE focused response task, preserving essential problem data, "
            "target criterion, evidence_scope and required depth. Do not truncate the question."
        )
    return errors


def _hard_contract_errors(question: Question, context: dict[str, object]) -> list[str]:
    contract = context["required_question_contract"]
    errors: list[str] = []
    if "recheck_sources" in context:
        words = re.findall(r"\w+", question.text.casefold())
        near_source = any(SequenceMatcher(None, words, re.findall(r"\w+", source.casefold()), autojunk=False).ratio() >= 0.87
                          for source in context["recheck_sources"])
        scope = " ".join(question.evidence_scope.casefold().split())
        source_scopes = {" ".join(s.casefold().split()) for s in context["source_scopes"] if s}
        if near_source:
            errors.append("Use a new concrete scenario distinct from the earlier attempt.")
        if scope in source_scopes:
            errors.append(
                f"evidence_scope '{question.evidence_scope}' is already used in source_scopes; "
                "choose a distinct concrete evidence_scope for the new scenario."
            )
    if question.mode != contract["mode"]:
        errors.append("mode must equal required_question_contract.mode exactly")
    objective = context.get("objective", {})
    if objective.get("skill_id", "").lower() in {"s3", "aws-s3", "amazon-s3"}:
        criteria = objective.get("criteria", [])
        # Mentioning a database destination is valid context. Asking which database
        # privileges to grant belongs to a different access boundary.
        task = re.split(r"(?<=[.!?])\s+|\n+", question.text)
        if (any(_DATABASE_PERMISSION.search(part) for part in task if "?" in part or
                re.search(r"\b(?:hãy|bạn sẽ|explain|describe|which|grant)\b", part, re.I))
                and not any(_DATABASE_PERMISSION.search(c.get("at_target", "")) for c in criteria)):
            errors.append("Assess access to the S3 object or prefix. Do not require database privileges.")
    if question.mode == Mode.TECHNICAL_EXPLANATION:
        task = question.text.split("\n\n")[-1]
        if requests_code(task) or re.search(r"\bbạn (?:sẽ )?viết câu lệnh\b", task, re.I):
            errors.append("Ask for a verbal explanation of the operation, without requiring a code or SQL submission.")
    if question.depth != contract["depth"]:
        errors.append("depth must equal required_question_contract.depth exactly (L1–L4, not proficiency)")
    if "difficulty" in contract:
        from .question_material import false_removal_premise, inconsistent_index_claim
        prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", question.text))
        request = re.search(r"(?im)(?:^|[.!?:]\s+)\s*(?:explain|describe|design|implement|identify|write)\s+"
                            r"[^.!?\n]+", prose)
        if request and len(re.findall(r"\b(?:the|and|of|from|with|how|what|which|this|that|when|to)\b",
                                      request[0], re.I)) >= 4:
            errors.append("Use Vietnamese throughout the question, including the task after the JD reference.")
        if question.mode == Mode.DEBUGGING and inconsistent_index_claim(prose):
            errors.append("The asserted get(index) result contradicts the stated list. Verify the trace before asking.")
        if (context.get("interaction_mode") == "VOICE" and re.search(
                r"\b(?:nêu|viết|đọc|cho biết)\s+(?:một\s+)?(?:câu lệnh|dòng (?:mã|code))\b", prose, re.I)):
            errors.append("VOICE asks for the result or operation in words, without requiring source syntax.")
        if false_removal_premise(question.text):
            errors.append("False premise: removing the penultimate element here ends iteration without "
                          "ConcurrentModificationException. Use an independently verifiable case.")
        for key in ("difficulty", "variant_id", "evidence_role"):
            if getattr(question, key, None) != contract[key]:
                errors.append(f"{key} must match the approved variant exactly")
        voice_hard_max = voice_word_limits(context)[1]
        if context.get("interaction_mode") == "VOICE" and (question.requires_code or question.coding_spec
                or "```" in question.text or len(question.text.split()) > voice_hard_max):
            errors.append(f"VOICE requires a self-contained spoken task of at most {voice_hard_max} words")
        if question.depth >= 3 and re.fullmatch(
            r"(?:what is [^?]+|[^?.!]+ (?:là gì|nghĩa là gì))\s*\?", question.text.strip(), re.I
        ):
            errors.append("WRONG_DEPTH: a definition alone cannot demonstrate L3 or L4")
    if question.mode == Mode.CODING and (platform := _mismatched_native_ui_platform(question.text, context)):
        errors.append(f"Keep the selected criterion's {platform} platform. A CV or JD alternative does not change it.")
    errors.extend(_diagnostic_content_errors(question, context))
    if not question.evidence_scope.strip():
        errors.append("evidence_scope must be a nonempty stable case identifier")
    if "evidence_scope" in contract and question.evidence_scope != contract["evidence_scope"]:
        errors.append("CLARIFY must preserve required_question_contract.evidence_scope exactly")
    if len(question.criterion_ids) != 1 or question.criterion_ids != contract["criterion_ids"]:
        errors.append("criterion_ids must equal required_question_contract.criterion_ids exactly, with ONE criterion")
    return errors


def _diagnostic_content_errors(question: Question, context: dict[str, object]) -> list[str]:
    action = context.get("action")
    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", question.text))
    if action == Action.CLARIFY and _repeats_prior_request(prose, context):
        return ["This clarification repeats substantially the same request. Ask only for one missing part."]
    if question.mode == Mode.DESIGN and question.depth == 4 and _asks_only_for_design_labels(prose):
        return ["L4 design must ask how one mechanism handles a constraint. "
                "A component name, storage location or identifier alone is insufficient."]
    if action not in {Action.EASIER, Action.SIMPLIFY}:
        return []
    if _LABELED_CHOICES.search(prose):
        return ["Ask an open-ended prerequisite question without labeled answer options."]
    if any(contains_term(question.text, term) for term in context.get("answer_terms_to_withhold", [])):
        return ["Do not name a method from the target answer that was absent from the preceding question and answer. "
                "Ask about the prerequisite in plain language."]
    if question.depth != 1:
        return []
    if question.requires_code or question.coding_spec is not None or (
        question.mode in {Mode.CODING, Mode.DEBUGGING} and _AUTHOR_CODE_REQUEST.search(prose)
    ):
        return ["L1 diagnostic must test recognition or explanation without asking the candidate to author code."]
    if question.mode == Mode.CODING and _adds_worked_implementation(question.text, context):
        return ["The L1 probe introduces implementation details for the preceding coding problem. "
                "Use input data or describe the behavior without supplying the operation or worked code."]
    return []


def _mismatched_native_ui_platform(text: str, context: dict[str, object]) -> str | None:
    criteria = context.get("objective", {}).get("criteria", [])
    if not criteria:
        return None
    expected = " ".join(criteria[0].get(key, "") for key in ("at_target", "expected_evidence"))
    platforms = [name for name, rule in _NATIVE_UI.items() if rule.search(expected)]
    if len(platforms) != 1:
        return None
    task = " ".join(part for part in re.split(r"(?<=[.!?])\s+|\n+", text)
                    if not re.match(r"\s*(?:JD|mô tả công việc|trong CV|hồ sơ của bạn)\b", part, re.IGNORECASE))
    required = platforms[0]
    if not _NATIVE_UI[required].search(task) and any(
        rule.search(task) for name, rule in _NATIVE_UI.items() if name != required
    ):
        return required
    return None


def _repeats_prior_request(prose: str, context: dict[str, object]) -> bool:
    previous, _ = _previous_question_and_answer(context)
    if not previous:
        return False
    previous_prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", previous))
    original, proposed = (_last_request_words(text) for text in (previous_prose, prose))
    claim = context.get("objective", {}).get("claim", "")
    if _BOUNDARY_TESTING.search(claim) and all(
        _BOUNDARY_VALUES_REQUEST.search(request) and not _ONE_BOUNDARY.search(request)
        for request in (" ".join(original), " ".join(proposed))
    ):
        return True
    if min(len(original), len(proposed)) < _MIN_WORDS_FOR_REPEAT_COMPARISON:
        return False
    similarity = SequenceMatcher(None, original, proposed, autojunk=False).ratio()
    return similarity >= _CLARIFICATION_REPEAT_THRESHOLD


def _last_request_words(text: str) -> list[str]:
    clauses = re.split(r"(?<=[.!?])\s+|\n+", text.strip().casefold())
    request = next((clause for clause in reversed(clauses) if clause.endswith("?")), clauses[-1])
    return re.findall(r"\w+", request)


def _asks_only_for_design_labels(prose: str) -> bool:
    match = _DESIGN_LABEL_REQUEST.search(prose)
    if match is None:
        return False
    # Mentioning trade-offs in a JD lead-in does not ask the candidate to reason about one.
    start = max(prose.rfind(separator, 0, match.start()) for separator in (".", "?", "!", "\n"))
    return _DESIGN_REASONING_REQUEST.search(prose[start + 1:]) is None


def _adds_worked_implementation(text: str, context: dict[str, object]) -> bool:
    previous, answer = _previous_question_and_answer(context)
    visible = " ".join(f"{previous} {answer}".casefold().split())
    if not _AUTHOR_CODE_REQUEST.search(visible):
        return False
    fragments = [body for _, body in _CODE_FENCE.findall(text) + _INLINE_CODE.findall(text)]
    new_code = [fragment for fragment in fragments if " ".join(fragment.casefold().split()) not in visible]
    return any(_WORKED_CODE.search(fragment) for fragment in new_code) or (
        _OUTER_JOIN.search(text) is not None and _OUTER_JOIN.search(visible) is None
    )


def _previous_question_and_answer(context: dict[str, object]) -> tuple[str, str]:
    history = context.get("history")
    if not history:
        return "", ""
    previous = history[-1]
    if isinstance(previous, dict):
        previous_question, answer = previous.get("question"), previous.get("answer")
    else:
        previous_question, answer = previous.question, previous.answer
    prior_text = previous_question.get("text") if isinstance(previous_question, dict) else getattr(
        previous_question, "text", previous_question,
    )
    return prior_text or "", answer or ""


def neutral_assessment_wording(question: Question, action: Action, jd_sources: list[str]) -> Question:
    """Trim answer examples from mechanism probes and preserve an explicitly optional JD exercise."""
    text = question.text
    if action == Action.CLARIFY and question.mode == Mode.TECHNICAL_EXPLANATION:
        text = re.sub(r"(\b(?:cơ chế|ràng buộc|biện pháp) nào)\s*[,—–-]\s*(?:ví dụ|chẳng hạn)\b"
                      r"[^?\n`]{3,350}\?", r"\1?", text, flags=re.I)
    claim = re.match(r"^JD (?:của vị trí )?(?:(?:có ghi|nêu|ghi)(?: rằng)? sẽ có|(?:có )?yêu cầu (?:làm|viết)) "
                     r"(?P<exercise>bài (?:SQL|coding Python))\b", text, re.I)
    if claim:
        exercise = re.escape(claim["exercise"]) + r"\b"
        optional = r"\bcó thể (?:có|triển khai) " + exercise
        required = r"\b(?:sẽ có|phải làm|bắt buộc(?: làm)?|yêu cầu làm) " + exercise
        if any(re.search(optional, span, re.I) for span in jd_sources) and not any(
                re.search(required, span, re.I) for span in jd_sources):
            text = "Theo JD, có thể có " + text[claim.start("exercise"):]
    return question if text == question.text else question.model_copy(update={"text": text})


def validate_question(question: Question, context: dict[str, object]) -> ValidationOutcome:
    hard_errors = _hard_contract_errors(question, context)
    soft_errors = _grounding_errors(question.text, context)
    voice_soft_limit, voice_hard_limit = voice_word_limits(context)
    form_errors = question_form_errors(
        question.text, context.get("interaction_mode"), voice_max_words=voice_soft_limit,
    )
    if ("difficulty" in context["required_question_contract"] and context.get("action") == Action.INITIAL
            and not question.coding_spec and not context.get("history") and "MISSING_CODE" not in form_errors
            and _missing_referenced_code(question.text, opening=True)):
        form_errors["MISSING_CODE"] = (
            "The opening refers to absent material. Include the actual snippet in TEXT or state the inputs, "
            "operations and observed results explicitly in VOICE without referring to code."
        )
    for code, message in form_errors.items():
        if code == "LONG_VOICE_QUESTION" and len(question.text.split()) <= voice_hard_limit:
            soft_errors.append(message)
        else:
            hard_errors.append(message)
    return ValidationOutcome(hard_errors=hard_errors, soft_errors=soft_errors, missing_code="MISSING_CODE" in form_errors)


def question_errors(question: Question, context: dict[str, object]) -> list[str]:
    return validate_question(question, context).all_errors
