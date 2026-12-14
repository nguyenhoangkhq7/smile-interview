"""Bound eligibility to stated entry criteria, even when the model over-extracts."""
import re

from .models import AcademicStatus, Certification, Education, Experience, GPA, Group, Language, Manual, Requirement

_DURATION = re.compile(
    r"\b(?P<count>\d+(?:[.,]\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)\s*\+?[\s-]*"
    r"(?P<unit>years?|yrs?|months?|mos?|năm|tháng)\b", re.I,
)
_EDUCATION = re.compile(
    r"\b(?:c?gpa|degree|bachelor|master|phd|bsc|msc|diploma|university|college|students?|graduate[ds]?|"
    r"enrolled|đang học|final[- ]year|đại học|cao đẳng|sinh viên|tốt nghiệp|cử nhân|thạc sĩ|tiến sĩ|điểm trung bình)\b", re.I,
)
_NEGATED = re.compile(
    r"\b(?:không (?:yêu cầu|cần|bắt buộc)|not (?:required|mandatory)|no experience required)\b", re.I,
)
_CREDENTIAL = re.compile(
    r"\b(?:certified|certifications?|certificates?|chứng chỉ|chứng nhận|CKA|CKAD|CKS|PMP|CISSP|CCNA|CCNP|ITIL|OSCP|CPA|ISTQB|CFA|SAA-C03)\b", re.I,
)
_OPTIONAL = re.compile(
    r"\b(?:nice[- ]to[- ]have|preferred|optional|bonus|is a plus|là lợi thế|điểm cộng|ưu tiên)\b", re.I,
)
_HEADING = re.compile(
    r"^(?:requirements?|required(?: qualifications)?|must[- ]have|yêu cầu(?: bắt buộc)?|"
    r"nice[- ]to[- ]have|preferred(?: qualifications)?|optional|điểm cộng|ưu tiên)\s*:?\s*$", re.I | re.M,
)
_LANGUAGE = re.compile(r"\b(?:IELTS|TOEIC|JLPT|CEFR|TOEFL)\b", re.I)
_WORDS = ("one two three four five six seven eight nine ten", "một hai ba bốn năm sáu bảy tám chín mười")
_COUNTS = {word: i for words in _WORDS for i, word in enumerate(words.split(), 1)}
_RANGE = re.compile(r"\d\s*(?:[-–—]|to|đến)\s*\d+\s*(?:years?|months?|năm|tháng)\b", re.I)
_LOWER = re.compile(
    r"\d\s*\+|(?:years?|months?|năm|tháng)\s*\+|\b(?:at least|over|more than|ít nhất|trên|hơn|trở lên)\b", re.I,
)


def lower_bound_only(quote: str) -> bool:
    return bool(_LOWER.search(quote))


def durations(quote: str) -> list[float]:
    if _RANGE.search(quote):
        return []
    result = []
    for match in _DURATION.finditer(quote.casefold()):
        count, unit = match.groups()
        value = _COUNTS[count] if count in _COUNTS else float(count.replace(",", "."))
        result.append(value * (12 if unit.startswith(("y", "năm")) else 1))
    return result


def distinct_requirements(items: dict[str, Requirement]) -> dict[str, Requirement]:
    """Keep the scoped minimum when the same threshold also appears as a generic headline."""
    scoped = {c.months for c in items.values() if isinstance(c, Experience)
              and c.domain and c.domain.casefold() != "any" and c.priority == "required"
              and c.operator == ">=" and durations(c.quote) == [c.months]}
    seen = set()
    result = {}
    for key, item in items.items():
        if (isinstance(item, Experience) and (item.domain or "").casefold() == "any"
                and item.operator == ">=" and item.months in scoped
                and durations(item.quote) == [item.months]
                and re.fullmatch(r"\s*(?:of\s+)?(?:experience|kinh nghiệm)[.\s]*",
                                 _DURATION.sub("", item.quote), re.I)):
            continue
        signature = item.model_dump_json()
        if signature not in seen:
            result[key] = item
            seen.add(signature)
    return result


def _optional_section(quote: str, jd: str) -> bool:
    position = " ".join(jd.split()).find(quote)
    if position < 0:
        return False
    headings = [m for m in _HEADING.finditer(jd)
                if len(" ".join(jd[:m.start()].split())) <= position]
    return bool(headings and _OPTIONAL.search(headings[-1].group()))


def in_scope(condition: Requirement, jd: str = "") -> bool:
    quote = " ".join(condition.quote.split())
    if isinstance(condition, Group):
        return any(in_scope(c, jd) for c in condition.children)
    if _NEGATED.search(quote):
        return False
    if isinstance(condition, Experience):
        return bool(_DURATION.search(quote))
    if isinstance(condition, (Education, AcademicStatus)):
        return bool(_EDUCATION.search(quote))
    if isinstance(condition, GPA):
        return bool(re.search(r"\b(?:c?gpa|điểm trung bình|đtb)\b", quote, re.I))
    if isinstance(condition, Language):
        return bool(_LANGUAGE.search(quote))
    if isinstance(condition, Manual) and (
        _EDUCATION.search(quote) or _DURATION.search(quote) or _LANGUAGE.search(quote)
    ):
        return True
    return (isinstance(condition, (Certification, Manual)) and condition.priority == "required"
            and bool(_CREDENTIAL.search(quote)) and not _OPTIONAL.search(quote)
            and not _optional_section(quote, jd))
