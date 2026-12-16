"""General deterministic validation for Calibrated V1 questions: contracts, single task, and source framing."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re

from .coding_intent import requests_code
from .models import Action, Criterion, Mode, Question

VOICE_MAX_WORDS = 90
VOICE_SOFT_MAX_WORDS = 120
VOICE_FRAMING_WORD_ALLOWANCE = 15
MAX_QUOTED_JD_WORDS = 40

_MISSING_JD_FRAMING = "Add a brief link to a specific fact in the JD excerpt before the task."
_MISSING_CV_FRAMING = "Briefly link the task to a relevant fact from the candidate's CV excerpt before asking."

_DIRECTIVE = r"(?:hãy|(?:bạn|em)\s+(?:sẽ|cần)|please)"
_TASK_VERB = (
    r"(?:phân tích|chẩn đoán|xác định|chỉ ra|nêu|liệt kê|xác minh|giải thích|mô tả|trình bày|đề xuất|viết|triển khai|"
    r"thiết kế|sửa|so sánh|kiểm thử|analy[sz]e|diagnose|identify|explain|describe|propose|"
    r"write|implement|design|fix|compare|test)"
)
_SECOND_WORK_PRODUCT = (
    r"(?:đề xuất|viết|triển khai|thiết kế|sửa|"
    r"so sánh(?!\s+(?:đánh đổi|chi phí|ưu\s*nhược|độ trễ|trade[- ]?offs?))|"
    r"kiểm thử|propose|write|implement|design|fix|"
    r"compare(?!\s+(?:the\s+)?trade[- ]?offs?)|test)"
)
_COMBINED_REQUESTS = re.compile(
    rf"\b{_DIRECTIVE}\s+{_TASK_VERB}\b[^.!?;]*?\b(?:và|rồi|sau đó|and|then)\s+"
    rf"(?:{_DIRECTIVE}\s+)?{_SECOND_WORK_PRODUCT}\b",
    re.IGNORECASE,
)
_EXTRA_CHANGE_REQUEST = re.compile(
    r"\b(?:gì|nào|ra sao|thế nào)\b[^?!.]*\b(?:và|rồi|đồng thời)\s+(?:(?:bạn|em)\s+)?"
    r"(?:(?:có(?:\s+cần)?|sẽ|cần)\s+(?:đổi|sửa|thay đổi|cập nhật)\b|"
    r"(?:sẽ\s+)?(?:chọn|viết)\b|(?:mệnh đề|biểu thức)\s+nào\b)",
    re.IGNORECASE,
)
_LABELED_CHOICES = re.compile(r"\(A\).+\(B\)|(?:^|\n)\s*A[.)].+\n\s*B[.)]", re.IGNORECASE | re.DOTALL)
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
    r"\b(?:(?:đoạn )?(?:mã(?: nguồn)?|code|sql)\s+(?:(?:ở|bên)\s+)?trên|(?:code|snippet|query) above)\b",
    re.IGNORECASE,
)
_OPENING_REFERENCE = re.compile(
    r"\b(?:lớp|hàm|phương thức|class|function)\s+`?\w+`?\s+(?:(?:ở|bên)\s+)?(?:trên|dưới đây)\b"
    r"|\b(?:dựa (?:trên|vào)|căn cứ vào)\s+(?:đoạn mã|đoạn code)\b"
    r"|\bvới đoạn (?:mã|code) (?:dùng|sử dụng) [^.!?\n]+,\s*(?:mong đợi|kỳ vọng)\b",
    re.IGNORECASE,
)
_AUTHOR_CODE_REQUEST = re.compile(
    r"\b(?:hãy|(?:bạn|em)(?:\s+(?:sẽ|cần|hãy|có thể))?)\s+(?:tự\s+)?(?:viết|cài đặt|triển khai|lập trình)\b",
    re.IGNORECASE,
)
_WORKED_CODE = re.compile(
    r"(?im)^[ \t]*(?:select\b.+\bfrom\b|(?:left|right|inner|outer|full|cross)\s+join\b|"
    r"(?:group|order)\s+by\b|(?:async\s+)?def\s+\w+\s*\(|"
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
    r"|(?:if|for|while)[ \t]+(?:\(|[^\n]+:[ \t]*$))",
    re.IGNORECASE | re.MULTILINE,
)
_HARNESS_LEAK = re.compile(
    r"(?im)(?:^|\b)(?:expected\s+output\s*:|reference\s+solution\s*:|entry\s*point\s*:|"
    r"hidden_tests\b|sample_tests\b|setup_sql\b|--\s*(?:setup|entry\s*point)\b)",
)
_EMPTY_CODE_LINE = re.compile(r"\s*(?:\.{3}|…|(?:#|//|--).*|\[?(?:todo|code here|đoạn mã)\]?)?\s*", re.IGNORECASE)
_ANSWER_TERMS = re.compile(
    r"`([A-Za-z][\w.#-]*)`"
    r"|(?<!\w)([A-Z][a-z0-9]+(?:[ \t]+(?:[a-z]{2,4} )?[A-Z][a-z0-9]+)+"
    r"|[A-Z]{2,}[A-Z0-9]*|[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)+)(?!\w)"
)


@dataclass(frozen=True)
class ValidationOutcome:
    hard_errors: list[str]
    soft_errors: list[str]
    missing_code: bool = False

    @property
    def all_errors(self) -> list[str]:
        return [*self.hard_errors, *self.soft_errors]


def contains_term(text: str, term: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", " ".join(text.split()).casefold()) is not None


def protected_answer_terms(criterion: Criterion, visible_context: str) -> list[str]:
    rubric = "\n".join((criterion.expected_evidence, criterion.at_target, criterion.above_target))
    terms: set[str] = set()
    for quoted, plain in _ANSWER_TERMS.findall(rubric):
        words = (quoted or plain).split()
        terms.add(" ".join(words).casefold())
        if len(words) > 1:
            terms.update(word.casefold() for word in words if word[0].isupper())
    return sorted(term for term in terms if not contains_term(visible_context, term))


def has_code_block(text: str) -> bool:
    return any(
        not _EMPTY_CODE_LINE.fullmatch(line)
        for _, block in _CODE_FENCE.findall(text)
        for line in block.splitlines()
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
    if (
        context.get("action") not in {Action.CLARIFY, Action.EASIER}
        or question.mode != Mode.DEBUGGING
        or context.get("interaction_mode") != "TEXT"
        or has_code_block(question.text)
        or not _PREVIOUS_CODE_REFERENCE.search(_INLINE_CODE.sub("", question.text))
    ):
        return question
    previous, _ = _previous_question_and_answer(context)
    blocks = list(_CODE_FENCE.finditer(previous))
    if len(blocks) != 1 or not has_code_block(previous):
        return question
    return question.model_copy(update={"text": f"{blocks[0].group().rstrip()}\n\n{question.text}"})


def single_question(text: str) -> bool:
    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", text))
    prose = re.sub(r"https?://[^\s<>]+", "", prose)
    prose = re.sub(r'''(["'])[^\s"']*\1''', "", prose)
    if prose.count("?") > 1:
        return False
    if _COMBINED_REQUESTS.search(prose) or _EXTRA_CHANGE_REQUEST.search(prose):
        return False
    if re.search(
        r"\b(?:hãy|bạn hãy)\b.+?[.!;]\s*(?:sau đó|tiếp theo),?\s*(?:bạn\s+)?hãy\b",
        prose,
        re.IGNORECASE | re.DOTALL,
    ):
        return False
    items = re.findall(r"^\s*(?:\d+[.)]|[-*])\s+(.+)$", prose, re.MULTILINE)
    return sum(_response_request(item) for item in items) < 2


def first_question(text: str) -> str | None:
    """Offer a single complete first task to normal validators and reviewers."""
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
    """Return verified JD excerpt and whether a CV lead-in is required for this turn."""
    verification = context.get("verification_context")
    if not isinstance(verification, dict) or context.get("history"):
        return "", False
    jd_excerpt = verification.get("jd_excerpt")
    use_cv = bool(verification.get("detail_to_verify") and context.get("cv_evidence"))
    return jd_excerpt if isinstance(jd_excerpt, str) else "", use_cv


def _grounding_errors(text: str, context: dict[str, object]) -> list[str]:
    jd_excerpt, use_cv = required_framing(context)
    if not jd_excerpt and not use_cv:
        return []
    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", text))
    sentences = re.split(r"(?<=[.!?])\s+|\n+", prose.strip())
    framing = [sentence for sentence in sentences[:-1] if not sentence.rstrip().endswith("?")]
    prefix = re.match(r"^([^.!?\n:]{1,100}):\s+\S", prose.strip())
    if prefix and _JD_REFERENCE.search(prefix[1]):
        framing.append(prefix[1])
    errors: list[str] = []
    if jd_excerpt:
        objective = context.get("objective")
        skill_id = objective.get("skill_id", "") if isinstance(objective, dict) else ""
        errors.extend(_jd_grounding_errors(jd_excerpt, framing, skill_id))
    if use_cv and not any(_CV_REFERENCE.search(sentence) for sentence in framing):
        errors.append(_MISSING_CV_FRAMING)
    project = (context.get("verification_context") or {}).get("project") if isinstance(context.get("verification_context"), dict) else None
    if use_cv and project and project.casefold() not in text.casefold():
        errors.append("Use the verified project name and link its quoted contribution to this task.")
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
    errors: dict[str, str] = {}
    if not single_question(text):
        errors["MULTIPLE_TASKS"] = "Ask exactly ONE response task; remove independent subquestions or numbered requests"
    if _missing_referenced_code(text):
        errors["MISSING_CODE"] = (
            "The question refers to a missing code snippet. Include the actual code inline in a Markdown "
            "code block for TEXT, or describe its exact behavior and inputs aloud for VOICE without "
            "referring to an absent snippet."
        )
    if _HARNESS_LEAK.search(text):
        errors["HARNESS_LEAK"] = (
            "Do not put raw sandbox/test-harness blocks ('-- Setup', '-- Entry Point', 'Expected Output:', "
            "'Reference Solution', or raw INSERT seed/test JSON) inside question.text. Keep question.text "
            "clean natural Vietnamese; put starter_code and tests strictly inside coding_spec."
        )
    if interaction_mode == "VOICE" and len(text.split()) > voice_max_words:
        errors["LONG_VOICE_QUESTION"] = (
            f"VOICE question must use at most {voice_max_words} whitespace-separated words including scenario; "
            "rewrite concisely with ONE focused response task, preserving essential problem data."
        )
    return errors


def repeats_source(text: str, source: str) -> bool:
    words = re.findall(r"\w+", text.casefold())
    prior = re.findall(r"\w+", source.casefold())
    threshold = 0.76 if min(len(words), len(prior)) >= 30 else 0.87
    return SequenceMatcher(None, words, prior, autojunk=False).ratio() >= threshold


def _without_source_framing(text: str) -> str:
    paragraphs = text.split("\n\n")
    while len(paragraphs) > 1 and re.match(r"^(?:JD|CV)\s+(?:có ghi|ghi|nêu)", paragraphs[0].strip(), re.I):
        paragraphs.pop(0)
    return "\n\n".join(paragraphs)


def _hard_contract_errors(question: Question, context: dict[str, object]) -> list[str]:
    contract = context["required_question_contract"]
    errors: list[str] = []
    for other in context.get("other_questions", []):
        prior = other.get("question", "") if isinstance(other, dict) else str(other)
        if prior and repeats_source(_without_source_framing(question.text), _without_source_framing(prior)):
            errors.append("This repeats another criterion's question. Elicit different evidence with a distinct task.")
            break
    if "recheck_sources" in context:
        near_source = any(repeats_source(question.text, source) for source in context["recheck_sources"])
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
    if question.mode == Mode.TECHNICAL_EXPLANATION:
        task = question.text.split("\n\n")[-1]
        if requests_code(task) or re.search(r"\bbạn (?:sẽ )?viết câu lệnh\b", task, re.I):
            errors.append("Ask for a verbal explanation of the operation, without requiring a code or SQL submission.")
    if question.depth != contract["depth"]:
        errors.append("depth must equal required_question_contract.depth exactly (L1–L4, not proficiency)")

    prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", question.text))
    request = re.search(r"(?im)(?:^|[.!?:]\s+)\s*(?:explain|describe|design|implement|identify|write)\s+[^.!?\n]+", prose)
    if request and len(re.findall(r"\b(?:the|and|of|from|with|how|what|which|this|that|when|to)\b", request[0], re.I)) >= 4:
        errors.append("Use Vietnamese throughout the question, including the task after the JD reference.")
    if context.get("interaction_mode") == "VOICE" and re.search(
        r"\b(?:nêu|viết|đọc|cho biết)\s+(?:một\s+)?(?:câu lệnh|dòng (?:mã|code))\b", prose, re.I,
    ):
        errors.append("VOICE asks for the result or operation in words, without requiring source syntax.")
    for key in ("difficulty", "variant_id", "evidence_role"):
        if key in contract and getattr(question, key, None) != contract[key]:
            errors.append(f"{key} must match the approved variant exactly")
    if context.get("interaction_mode") == "VOICE" and (
        question.requires_code or question.coding_spec or "```" in question.text
    ):
        errors.append("VOICE requires a self-contained spoken task without code blocks or coding_spec")
    if question.depth >= 3 and len(prose.split()) <= 12 and re.fullmatch(
        r"(?:what is [^?]+|[^?.!]+ (?:là gì|nghĩa là gì))\s*\?", question.text.strip(), re.I,
    ):
        errors.append("WRONG_DEPTH: a definition alone cannot demonstrate L3 or L4")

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
        return [
            "L4 design must ask how one mechanism handles a constraint. "
            "A component name, storage location or identifier alone is insufficient."
        ]
    if action not in {Action.EASIER, Action.SIMPLIFY}:
        return []
    if _LABELED_CHOICES.search(prose):
        return ["Ask an open-ended prerequisite question without labeled answer options."]
    if any(contains_term(question.text, term) for term in context.get("answer_terms_to_withhold", [])):
        return [
            "Do not name a method from the target answer that was absent from the preceding question and answer. "
            "Ask about the prerequisite in plain language."
        ]
    if question.depth != 1:
        return []
    if question.requires_code or question.coding_spec is not None or (
        question.mode in {Mode.CODING, Mode.DEBUGGING} and _AUTHOR_CODE_REQUEST.search(prose)
    ):
        return ["L1 diagnostic must test recognition or explanation without asking the candidate to author code."]
    if question.mode == Mode.CODING and _adds_worked_implementation(question.text, context):
        return [
            "The L1 probe introduces implementation details for the preceding coding problem. "
            "Use input data or describe the behavior without supplying worked code."
        ]
    return []


def _repeats_prior_request(prose: str, context: dict[str, object]) -> bool:
    previous, _ = _previous_question_and_answer(context)
    if not previous:
        return False
    previous_prose = _INLINE_CODE.sub("", _CODE_FENCE.sub("", previous))
    original, proposed = (_last_request_words(text) for text in (previous_prose, prose))
    if min(len(original), len(proposed)) < _MIN_WORDS_FOR_REPEAT_COMPARISON:
        return False
    return SequenceMatcher(None, original, proposed, autojunk=False).ratio() >= _CLARIFICATION_REPEAT_THRESHOLD


def _last_request_words(text: str) -> list[str]:
    clauses = re.split(r"(?<=[.!?])\s+|\n+", text.strip().casefold())
    request = next((clause for clause in reversed(clauses) if clause.endswith("?")), clauses[-1])
    return re.findall(r"\w+", request)


def _asks_only_for_design_labels(prose: str) -> bool:
    match = _DESIGN_LABEL_REQUEST.search(prose)
    if match is None:
        return False
    start = max(prose.rfind(separator, 0, match.start()) for separator in (".", "?", "!", "\n"))
    return _DESIGN_REASONING_REQUEST.search(prose[start + 1:]) is None


def _adds_worked_implementation(text: str, context: dict[str, object]) -> bool:
    previous, answer = _previous_question_and_answer(context)
    visible = " ".join(f"{previous} {answer}".casefold().split())
    if not _AUTHOR_CODE_REQUEST.search(visible):
        return False
    fragments = [body for _, body in _CODE_FENCE.findall(text) + _INLINE_CODE.findall(text)]
    new_code = [fragment for fragment in fragments if " ".join(fragment.casefold().split()) not in visible]
    return any(_WORKED_CODE.search(fragment) for fragment in new_code)


def _previous_question_and_answer(context: dict[str, object]) -> tuple[str, str]:
    history = context.get("history")
    if not history:
        return "", ""
    previous = history[-1]
    if isinstance(previous, dict):
        previous_question, answer = previous.get("question"), previous.get("answer")
    else:
        previous_question, answer = previous.question, previous.answer
    prior_text = (
        previous_question.get("text")
        if isinstance(previous_question, dict)
        else getattr(previous_question, "text", previous_question)
    )
    return prior_text or "", answer or ""


def validate_question(question: Question, context: dict[str, object]) -> ValidationOutcome:
    hard_errors = _hard_contract_errors(question, context)
    soft_errors = _grounding_errors(question.text, context)
    voice_soft_limit, voice_hard_limit = voice_word_limits(context)
    form_errors = question_form_errors(
        question.text, context.get("interaction_mode"), voice_max_words=voice_soft_limit,
    )
    if (
        context.get("action") == Action.INITIAL
        and not question.coding_spec
        and not context.get("history")
        and "MISSING_CODE" not in form_errors
        and _missing_referenced_code(question.text, opening=True)
    ):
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
