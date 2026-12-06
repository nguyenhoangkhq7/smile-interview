"""Constraints shared by question review, grading and candidate-facing feedback."""
import re


_ALTERNATIVE = re.compile(r"\b(?:hoặc|or|either)\b", re.I)
_PAST_STORY = re.compile(
    r"\b(?:kể (?:lại |về )?(?:một|lần)|(?:tell|describe)\b.+\b(?:a time|an experience))",
    re.IGNORECASE,
)
_HELP = re.compile(r"(?:giúp|hộ|cho|gợi ý).{0,30}(?:trả lời|đáp án|lời giải|cách giải)|"
                   r"(?:đáp án|lời giải).{0,18}(?:là gì|đi)|(?:give|tell|show|help) .{0,24}(?:answer|solution)", re.I)
_INDEX = re.compile(r"\b(?:chỉ mục|index(?:es)?|đánh index)\b", re.I)
_WILDCARD_SCAN = re.compile(r"select\s+\*.{0,55}?(?:gây|khiến|buộc|dẫn đến|sẽ|luôn|causes?|forces?|requires?).{0,24}?"
                            r"(?:quét (?:toàn|cả)|full (?:table )?scan|sequential scan)", re.I)
_NEGATION = re.compile(r"(?:không|chưa chắc|not|never|doesn't|doesn’t)\b", re.I)


def has_alternative(text: str) -> bool:
    return bool(_ALTERNATIVE.search(text))


def asks_for_past_story(text: str) -> bool:
    return bool(_PAST_STORY.search(text))


def asks_only_for_benefit(question: str) -> bool:
    task = re.split(r"(?<=[.!?])\s+", question.strip())[-1]
    return bool(re.search(r"\b(?:giúp ích gì|có (?:tác dụng|lợi ích) gì|lợi ích (?:gì|nào)|what (?:is the benefit|are the benefits))\b", task, re.I)
                and not re.search(r"\b(?:cách (?:làm|thực hiện|triển khai)|cơ chế|các bước|như thế nào|bằng cách nào|vì sao|tại sao|how|why)\b", task, re.I))


def implementation_step(check: str) -> bool:
    return bool(re.search(r"\b(?:(?:copy|sao chép|chuyển) .+? (?:sang|tới|vào)|dùng nhiều (?:stage|giai đoạn)|"
                          r"(?:các bước|cú pháp|câu lệnh|đoạn mã|cơ chế (?:hoạt động|triển khai)))\b", check, re.I))


def accepts_scenario_instead_of_code(anchor: str) -> bool:
    return bool(re.search(r"(?:mã|code)\s+(?:hoặc|or)\s+(?:một\s+)?(?:ví dụ|tình huống|example|scenario)", anchor, re.I))


def alleges_wildcard_forces_scan(answer: str) -> bool:
    return any(not _NEGATION.search(claim.group()) for claim in _WILDCARD_SCAN.finditer(answer))


def narrowing_reason(criterion: dict, question: str) -> str:
    """Reject a compulsory artifact when the actual technical rubric offers an alternative."""
    target = criterion.get("at_target", "")
    if target.startswith("Giải thích đúng một khái niệm cơ bản về ") and re.search(
        r"\b(?:đề xuất|triển khai|implement|propose)\s+(?:(?:một|cách|a|an)\s+)?"
        r"(?:cải tiến|thay đổi|giải pháp|phương án|tối ưu|solution|improvement|change)\b", question, re.I
    ):
        return "Ở mức nền tảng, hãy hỏi về ý nghĩa hoặc tác dụng của một khái niệm. Bỏ yêu cầu đề xuất cải tiến."
    if not has_alternative(target):
        return ""
    code_or_example = accepts_scenario_instead_of_code(target)
    requires_code = re.search(r"(?:viết|kèm|đưa ra|write|provide)\s+(?:một\s+|a\s+)?(?:đoạn\s+)?(?:mã|code)", question, re.I)
    if code_or_example and requires_code and not re.search(r"(?:mã|code).{0,45}\b(?:hoặc|or)\b.{0,35}(?:ví dụ|tình huống|example|scenario)", question, re.I):
        return "Tiêu chí cho phép ví dụ thực tế. Hãy để ứng viên chọn ví dụ hoặc mã minh họa."
    # The preamble may quote the JD verbatim and still demand both paths in the actual question.
    sentences = re.split(r"(?<=[.!?])\s+", question.strip())
    task = next((sentence for sentence in reversed(sentences) if sentence.endswith("?")), sentences[-1])
    if (re.search(r"kiến thức cơ bản về .+? hoặc .+?(?:cách|xây dựng)", target, re.I)
            and not has_alternative(task)
            and (re.search(r"là gì\s*[,;]?\s*(?:và|rồi|đồng thời)\s+"
                           r"(?:cách|(?:nó\s+)?(?:giúp|hỗ trợ)|làm thế nào)", task, re.I)
                 or re.search(r"(?:định nghĩa|tạo|khai báo|triển khai|xây dựng|viết)\s+(?:một\s+)?"
                              r"(?:endpoint|api|component|biểu mẫu|form|lớp|hàm|mã)\b", task, re.I))):
        return "JD chấp nhận một trong hai cách thể hiện năng lực. Hãy giữ lựa chọn đó trong câu hỏi."
    return ""


def asks_for_answer(text: str) -> bool:
    return bool(_HELP.search(text))


def reveals_index(question: str, response: str) -> bool:
    return not _INDEX.search(question) and bool(_INDEX.search(response))


def validate_sql_feedback(text: str) -> None:
    for claim in _WILDCARD_SCAN.finditer(text):
        correction = text[claim.end():claim.end() + 80]
        if (not _NEGATION.search(claim.group()) and not re.search(
                r"(?:là (?:sai|chưa đúng)|không (?:chính xác|đúng)|is (?:false|incorrect))", correction, re.I)):
            raise ValueError("SELECT * selects columns. A full scan depends on predicates, indexes, statistics and cost. "
                             "Do not praise or repeat that misconception as a fact.")


def check_coaching(coaching, turns):
    if re.search(r"\b(?:phù hợp với (?:vai trò|vị trí)|(?:nên|đề nghị) tuyển dụng|"
                 r"(?:suitable|a good fit) for (?:the|this) role)\b", coaching.overall_summary, re.I):
        raise ValueError("Describe observed criterion performance without a hiring conclusion.")
    # Some generated questions start by quoting the entire JD. Assess the question the
    # candidate was actually asked and the frozen checks, excluding that introductory quote.
    angular_turns = [t for t in turns if t.skill_id.casefold() == "angular"]
    if angular_turns:
        asked = " ".join(
            re.split(r"[.!?]\s+", t.question.text.rstrip(".?!"))[-1] + " " +
            " ".join(req.check for req in t.evidence_requirements) for t in angular_turns
        )
        for finding in [coaching.overall_summary, *coaching.priority_gaps]:
            for sentence in re.split(r"[.!?]\s+", finding):
                if not re.search("angular", sentence, re.I) or not re.search(
                        r"chưa (?:có|biết|nêu|làm)|không (?:biết|nêu|làm)|thiếu", sentence, re.I):
                    continue
                for topic in (r"\bform\b|biểu mẫu", r"(?:tích hợp|kết nối)\s+(?:rest|api)|httpclient"):
                    if re.search(topic, sentence, re.I) and not re.search(topic, asked, re.I):
                        raise ValueError("Limit Angular findings to the asked component behavior. Other topics remain unverified.")
    texts = [coaching.overall_summary, *coaching.top_strengths, *coaching.priority_gaps,
             *coaching.actionable_study_steps, *coaching.turn_reference_answers.values()]
    for text in texts:
        validate_sql_feedback(text)
    return coaching
