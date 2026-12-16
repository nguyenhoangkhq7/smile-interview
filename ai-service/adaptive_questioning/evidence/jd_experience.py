"""Extract a minimum experience requirement and its original JD excerpt."""
import re


_NUMBER = r"\d{1,2}(?:[.,]\d{1,2})?"
_DURATION = re.compile(
    rf"(?<![\w.,])(?P<low>{_NUMBER})(?:\s*(?:[-–—~]|đến|tới|to)\s*(?P<high>{_NUMBER}))?"
    r"\s*\+?\s*(?P<unit>năm|years?|yrs?|yoe|tháng|months?)\b\+?", re.I)
_MINIMUM = r"(?:từ|ít nhất|tối thiểu|trên|at least|minimum(?: of)?|more than|>=|≥)"
_LIMIT = r"(?:tối đa|không quá|dưới|up to|less than|at most|[<≤]=?)"
_FIELD = re.compile(
    r"\b(?:kinh nghiệm(?: làm việc| chuyên môn)?|(?:(?:work|professional) )?experience)"
    rf"\s*[:\-–]?\s*(?:(?:{_MINIMUM}|{_LIMIT})\s*)?$", re.I)
_AFTER = re.compile(
    r"(?:\s+trở lên)?['’]?\s*(?:kinh nghiệm|làm việc|lập trình|phát triển phần mềm|"
    r"(?:of\s+)?(?:[\w+#.-]+\s+){0,4}experience|(?:of\s+)?(?:working|developing)\s+(?:in|with|as))\b", re.I)
_PREFIX = re.compile(rf"(?:\b{_MINIMUM}|[>≥]=?)\s*$", re.I)
_UPPER_BOUND = re.compile(rf"{_LIMIT}\s*$", re.I)
_OTHER_SUBJECT = re.compile(
    r"\b(?:công ty (?:chúng tôi )?(?:có|với)|chúng tôi có|our company|we have|thành lập|"
    r"làm việc (?:với|cùng)|được hướng dẫn bởi|work(?:ing)? with|reports? to|mentored by)\b", re.I)
_EXCLUDED = re.compile(
    r"\b(?:ưu tiên|là (?:một )?lợi thế|preferred|nice to have|a plus|optional|phúc lợi|sau mỗi)\b", re.I)


def _years(value: str, unit: str) -> float:
    amount = float(value.replace(",", "."))
    return amount / 12 if unit.lower() in {"tháng", "month", "months"} else amount


def _requirement(clause: str, duration: re.Match[str]) -> tuple[float, str] | None:
    before, after = clause[:duration.start()], clause[duration.end():]
    field, suffix = _FIELD.search(before), _AFTER.match(after)
    if _OTHER_SUBJECT.search(before) or not (field or suffix or duration["unit"].lower() == "yoe"):
        return None
    minimum = _years(duration["low"], duration["unit"])
    if duration["high"] and _years(duration["high"], duration["unit"]) < minimum:
        return None
    upper = _UPPER_BOUND.search(before)
    if upper and minimum > 1:
        return None
    prefix = field or upper or _PREFIX.search(before)
    start = prefix.start() if prefix else duration.start()
    end = duration.end() + (suffix.end() if suffix else 0)
    return (0 if upper else minimum), clause[start:end]


def required_experience(jd: str) -> tuple[float, str] | None:
    """Use the greatest required minimum, never add overlapping skill durations."""
    requirements = []
    for clause in re.split(r"[;\r\n•]|(?<=[.!?,])\s+", jd):
        if _EXCLUDED.search(clause):
            continue
        for duration in _DURATION.finditer(clause):
            if requirement := _requirement(clause, duration):
                requirements.append(requirement)
    return max(requirements, key=lambda item: item[0], default=None)
