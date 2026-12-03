"""Constraints shared by question review, grading and candidate-facing feedback."""
import re


_ALTERNATIVE = re.compile(r"\b(?:hoặc|or|either)\b", re.I)
_HELP = re.compile(r"(?:giúp|hộ|cho|gợi ý).{0,30}(?:trả lời|đáp án|lời giải|cách giải)|"
                   r"(?:đáp án|lời giải).{0,18}(?:là gì|đi)|(?:give|tell|show|help) .{0,24}(?:answer|solution)", re.I)
_INDEX = re.compile(r"\b(?:chỉ mục|index(?:es)?|đánh index)\b", re.I)
_WILDCARD_SCAN = re.compile(r"select\s+\*.{0,55}?(?:gây|khiến|buộc|dẫn đến|sẽ|luôn|causes?|forces?|requires?).{0,24}?"
                            r"(?:quét (?:toàn|cả)|full (?:table )?scan|sequential scan)", re.I)
_NEGATION = re.compile(r"(?:không|chưa chắc|not|never|doesn't|doesn’t)\b", re.I)


def has_alternative(text: str) -> bool:
    return bool(_ALTERNATIVE.search(text))


def narrowing_reason(criterion: dict, question: str) -> str:
    """Reject a compulsory artifact when the actual technical rubric offers an alternative."""
    target = criterion.get("at_target", "")
    if not has_alternative(target):
        return ""
    code_or_example = re.search(r"(?:mã|code)\s+(?:hoặc|or)\s+(?:một\s+)?(?:ví dụ|tình huống|example|scenario)", target, re.I)
    requires_code = re.search(r"(?:viết|kèm|đưa ra|write|provide)\s+(?:một\s+|a\s+)?(?:đoạn\s+)?(?:mã|code)", question, re.I)
    if code_or_example and requires_code and not re.search(r"(?:mã|code).{0,45}\b(?:hoặc|or)\b.{0,35}(?:ví dụ|tình huống|example|scenario)", question, re.I):
        return "Tiêu chí cho phép ví dụ thực tế. Hãy để ứng viên chọn ví dụ hoặc mã minh họa."
    # The preamble may quote the JD verbatim and still demand both paths in the actual question.
    task = re.split(r"[.!?]\s+(?=(?:Bạn|Anh|Chị|Hãy|Em|Explain|Describe|Please)\b)", question, flags=re.I)[-1]
    if (re.search(r"kiến thức cơ bản về .+? hoặc .+?(?:cách|xây dựng)", target, re.I)
            and re.search(r"là gì\s+và\s+cách", task, re.I) and not has_alternative(task)):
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
