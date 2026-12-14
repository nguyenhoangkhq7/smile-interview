"""Comparisons for credentials, academic stage and language exams."""
import re

from .models import AcademicRecord, AcademicStatus, Certification, Credential, Language, LanguageScore

_LEVELS = {"JLPT": ("N5", "N4", "N3", "N2", "N1"), "CEFR": ("A1", "A2", "B1", "B2", "C1", "C2")}
_STAGE = {
    "final_year": r"final[- ]year|last year student|sinh viên năm cuối",
    "recent_graduate": r"(?:recent|fresh) graduate|recently graduated|mới tốt nghiệp|vừa tốt nghiệp",
    "enrolled": r"students?|enrolled|pursuing|sinh viên|đang học",
    "graduated": r"graduated?|tốt nghiệp",
}
_NEGATIVE = re.compile(r"\b(?:do not hold|not certified|no|without|chưa có|không có|không sở hữu)\b", re.I)
_PENDING = re.compile(
    r"\b(?:preparing|planned|pursuing|pending|in progress|expired|course|training|khóa học|đang ôn|dự kiến|hết hạn|sắp thi)\b", re.I,
)
_TARGET = re.compile(
    r"\b(?:target|mock|goal|aiming|practice|mục tiêu|thi thử|dự kiến|listening|reading|writing|speaking)\b", re.I,
)


def _literal(name: str, quote: str) -> bool:
    normalized = " ".join(name.casefold().split())
    return bool(re.search(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", " ".join(quote.casefold().split())))


def certification(condition: Certification, records: list[Credential]):
    name = condition.name
    if not _literal(name, condition.quote):
        return "insufficient_evidence", "Chưa xác minh được tên chứng chỉ trong JD."
    verified = [r for r in records if _literal(name, r.quote) and _literal(r.name, r.quote)
                and not _PENDING.search(r.quote)]
    held = any(r.status == "held" and not _NEGATIVE.search(r.quote) for r in verified)
    absent = any(r.status == "absent" and _NEGATIVE.search(r.quote) for r in verified)
    if held and not absent:
        return "met", f"CV xác nhận ứng viên có chứng chỉ {name}."
    if absent and not held:
        return "not_met", f"CV xác nhận ứng viên chưa có chứng chỉ {name}."
    return "insufficient_evidence", f"Chưa xác nhận được ứng viên có chứng chỉ {name}."


def academic(condition: AcademicStatus, records: list[AcademicRecord]):
    if not re.search(_STAGE[condition.status], condition.quote, re.I):
        return "insufficient_evidence", "Chưa xác minh được tình trạng học tập mà JD yêu cầu."
    accepted = {"enrolled": {"final_year"}, "graduated": {"recent_graduate"}}
    relevant = [r for r in records if re.search(_STAGE[r.status], r.quote, re.I)
                and not re.search(r"chưa tốt nghiệp|not graduated|expected|dự kiến", r.quote, re.I)]
    if any(r.status == condition.status or r.status in accepted.get(condition.status, ()) for r in relevant):
        return "met", "CV xác nhận tình trạng học tập phù hợp với yêu cầu."
    if condition.status in ("graduated", "recent_graduate") and any(
        r.exclusive and r.status in ("enrolled", "final_year") for r in relevant
    ):
        return "not_met", "CV xác nhận ứng viên vẫn đang học chương trình duy nhất và chưa tốt nghiệp."
    return "insufficient_evidence", "Chưa có thông tin xác nhận tình trạng học tập theo yêu cầu."


def exam_rank(item: Language | LanguageScore) -> float | None:
    exam, level = item.exam, item.level.upper().replace(",", ".")
    quote = item.quote.replace(",", ".")
    match = re.search(rf"\b{exam}\b", quote, re.I)
    if not match or _TARGET.search(quote):
        return None
    segment = re.split(r"\b(?:IELTS|TOEIC|JLPT|CEFR)\b", quote[match.end():], maxsplit=1, flags=re.I)[0]
    if exam in _LEVELS:
        levels = _LEVELS[exam]
        return levels.index(level) if level in levels and _literal(level, segment) else None
    if not re.fullmatch(r"\d{1,3}(?:\.\d+)?", level):
        return None
    # "6" is not the achieved score in "IELTS 6.5".
    numbers = re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)", segment)
    score = float(level)
    if not numbers or float(numbers[0]) != score:
        return None
    if exam == "IELTS" and 0 <= score <= 9 and (score * 2).is_integer():
        return score
    if exam == "TOEIC" and 10 <= score <= 990 and score % 5 == 0:
        return score
    return None
