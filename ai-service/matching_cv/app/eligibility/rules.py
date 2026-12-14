"""Deterministic comparisons over source-grounded records."""
from datetime import datetime
import operator
import re

from .criteria import academic, certification, exam_rank
from .models import (
    AcademicStatus, Certification, Decision, Education, Experience, GPA, Grade, Language,
    LanguageScore, Period, Study,
)
from .policy import durations, lower_bound_only
from .scope import supports_environment, supports_period, technology_groups
from .work_history import is_ongoing

COMPARE = {">": operator.gt, ">=": operator.ge, "=": operator.eq, "<=": operator.le, "<": operator.lt}
Outcome = tuple[Decision, str]


def unknown(reason: str) -> Outcome:
    return "insufficient_evidence", reason


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def compare(value, operation, threshold, unit: str) -> Outcome:
    status = "met" if COMPARE[operation](value, threshold) else "not_met"
    return status, f"CV ghi {value:g}{unit}. JD yêu cầu {operation} {threshold:g}{unit}."


_DEGREE_LEVEL_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"\b(?:ph\.?d\.?|doctorate|doctoral)\b|(?:tiến\s+sĩ)", re.IGNORECASE), 4),
    (re.compile(r"\b(?:master(?:'s)?|m\.?s\.?c?\.?|m\.?e\.?n?g?\.?|m\.?a\.?)\b|(?:thạc\s+sĩ)", re.IGNORECASE), 3),
    (re.compile(r"\b(?:bachelor(?:'s)?|b\.?s\.?c?\.?|b\.?e\.?n?g?\.?|b\.?a\.?)\b|(?:đại\s+học|cử\s+nhân|kỹ\s+sư)", re.IGNORECASE), 2),
    (re.compile(r"\b(?:associate(?:'s)?|diploma)\b|(?:cao\s+đẳng)", re.IGNORECASE), 1),
)

_DEGREE_PREFIX_RE = re.compile(
    r"^(?:"
    r"tốt\s+nghiệp\s+đại\s+học|bằng\s+đại\s+học|đại\s+học|cử\s+nhân|kỹ\s+sư|thạc\s+sĩ|tiến\s+sĩ|"
    r"(?:bachelor|master|associate)(?:'s)?(?:\s+degree)?(?:\s+of\s+(?:science|engineering|arts|technology|business))?|"
    r"b\.?s\.?c?\.?|b\.?e\.?n?g?\.?|b\.?a\.?|m\.?s\.?c?\.?|m\.?e\.?n?g?\.?|ph\.?d\.?"
    r")(?:\s*(?:chuyên\s+ngành|ngành|in|of|:|\-|\–|\—)\s*)*",
    re.IGNORECASE,
)

_STILL_ENROLLED_RE = re.compile(
    r"\b(?:present|current|currently|pursuing|in\s+progress|ongoing|unfinished|dropped)\b|(?:hiện\s+tại|đang\s+học|chưa\s+tốt\s+nghiệp)",
    re.IGNORECASE,
)


def _extract_degree_level(value: str) -> int:
    for pat, level in _DEGREE_LEVEL_PATTERNS:
        if pat.search(value):
            return level
    return 0


def _strip_degree_prefix(value: str) -> str:
    cleaned = normalize(value)
    cleaned = _DEGREE_PREFIX_RE.sub("", cleaned).strip(" :-–—")
    cleaned = re.sub(r"^(?:chuyên\s+ngành|ngành)\s+", "", cleaned).strip()
    return {
        "công nghệ thông tin": "information technology",
        "kỹ thuật phần mềm": "software engineering",
        "công nghệ phần mềm": "software engineering",
        "khoa học máy tính": "computer science",
    }.get(cleaned, cleaned)


def _has_past_graduation_year(quote: str) -> bool:
    if not quote or _STILL_ENROLLED_RE.search(quote):
        return False
    current_year = datetime.now().year
    years = [int(y) for y in re.findall(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", quote)]
    return bool(years) and max(years) < current_year


def _education_field_matches(record_val: str | None, condition_val: str, field_name: str, quote: str = "") -> bool:
    norm_rec = normalize(record_val or "")
    norm_cond = normalize(condition_val)
    if field_name == "status" and not norm_rec and norm_cond == "graduated" and _has_past_graduation_year(quote):
        return True
    if not norm_rec or not norm_cond:
        return False
    if norm_rec == norm_cond:
        return True
    if field_name != "degree":
        return False
    # Support OR-separated and comma+OR lists of majors/degrees in JD
    has_disjunction = bool(re.search(r"\s+(?:or|hoặc)\s+|/", norm_cond))
    raw_alts = re.split(r"\s+(?:or|hoặc)\s+|/|,\s*", norm_cond) if has_disjunction else [norm_cond]
    rec_core = _strip_degree_prefix(norm_rec)
    rec_level = _extract_degree_level(norm_rec)
    default_cond_level = _extract_degree_level(norm_cond)
    for alt in raw_alts:
        alt_clean = alt.strip(" ,.;:()")
        if not alt_clean:
            continue
        alt_level = _extract_degree_level(alt_clean) or default_cond_level
        if rec_level > 0 and alt_level > 0 and rec_level < alt_level:
            continue
        alt_core = _strip_degree_prefix(alt_clean)
        if norm_rec == alt_clean or (rec_core and alt_core and rec_core == alt_core):
            return True
    return False


def education(condition: Education, records: list[Study]) -> Outcome:
    fields = [key for key in ("school", "degree", "status") if getattr(condition, key)]
    if not fields:
        return unknown("JD chưa nêu rõ tiêu chí học vấn.")
    excluded = False
    for record in records:
        matches = [
            _education_field_matches(getattr(record, key), getattr(condition, key), key, quote=record.quote)
            for key in fields
        ]
        if all(matches):
            return "met", "Thông tin của cùng một chương trình học đáp ứng các yêu cầu đã nêu."
        if record.exclusive and all(getattr(record, key) for key in fields):
            excluded = True
    if excluded:
        return "not_met", "CV xác nhận thông tin học vấn loại trừ điều kiện này."
    return unknown("Chưa có đủ bằng chứng về chương trình học đáp ứng điều kiện.")


def grade_in_quote(value: float | None, quote: str) -> bool:
    numbers = re.findall(r"(?<!\d)\d+(?:[.,]\d+)?", quote)
    return value is not None and any(float(n.replace(",", ".")) == value for n in numbers)


def supported_grade(item: GPA | Grade) -> bool:
    return (item.scale is not None and item.scale > 0 and item.value is not None
            and item.value <= item.scale and grade_in_quote(item.value, item.quote)
            and grade_in_quote(item.scale, item.quote))


def grade(condition: GPA, records: list[Grade]) -> Outcome:
    if not condition.operator or not supported_grade(condition):
        return unknown("Chưa xác minh được ngưỡng hoặc thang GPA trong JD.")
    if not records or any(not supported_grade(r) or r.scale != condition.scale for r in records):
        return unknown("Cần GPA có bằng chứng trên cùng thang điểm với JD.")
    values = {r.value for r in records}
    if len(values) != 1:
        return unknown("CV có nhiều GPA khác nhau, cần xác định GPA áp dụng.")
    return compare(values.pop(), condition.operator, condition.value, f"/{condition.scale:g}")


def month_index(value: str) -> int:
    year, month = map(int, value.split("-"))
    return year * 12 + month


def sequential_months(records: list[Period]) -> int:
    # The caller orders records by their verified positions in the original CV.
    chain: dict[str, int] = {}
    for role in records:
        if role.quote in chain or (role.start and role.end):
            continue
        duration = role.months or 0
        previous = chain.get(role.after_quote or "", 0)
        chain[role.quote] = previous + duration
    return max(chain.values(), default=0)


def confirmed_months(records: list[Period]) -> int:
    # Count the union of dated intervals. Undated roles can overlap any of these.
    intervals = sorted((month_index(r.start), month_index(r.end))
                       for r in records if r.start and r.end and r.start <= r.end)
    counted, last = 0, -1
    for start, end in intervals:
        counted += max(0, end - max(last + 1, start) + 1)
        last = max(last, end)
    return max(counted, sequential_months(records))


def _history_note(roles: list[Period], months: int) -> str:
    if not months:
        return ""
    current = [r.end for r in roles if r.end and is_ongoing(r)]
    until = f" đến tháng {max(current)[5:]}/{max(current)[:4]}" if current else ""
    return f"Các giai đoạn làm việc phù hợp{until} có tổng thời gian {months} tháng, đã loại phần trùng."


def _compare_total(condition: Experience, total: int, lower: int) -> Outcome:
    status, reason = compare(total, condition.operator, condition.months, " tháng")
    if total >= lower:
        return status, reason
    # An older stated total may trail an ongoing job. Only decide if the
    # discrepancy cannot change whether the minimum was reached.
    if condition.operator in (">=", ">") and status == "met":
        return status, reason + " Hai nguồn khác nhau về thời lượng nhưng đều đủ ngưỡng."
    return unknown(f"CV ghi {total} tháng nhưng lịch sử công việc cho kết quả khác. Cần xác minh tổng thời gian.")


def _compare_minimum(condition: Experience, lower: int, note: str) -> Outcome:
    op, threshold = condition.operator, condition.months
    evidence = note or f"Đã xác nhận ít nhất {lower} tháng."
    if op in (">", ">=") and COMPARE[op](lower, threshold):
        return "met", f"{evidence} JD yêu cầu {op} {threshold} tháng."
    if op in ("<", "<=", "=") and (lower > threshold or (op == "<" and lower == threshold)):
        return "not_met", f"{evidence} Thời gian này vượt giới hạn trong JD."
    return unknown(f"{evidence} Chưa đủ dữ liệu để so với ngưỡng {op} {threshold} tháng.")


def _duration_supported(row: Period) -> bool:
    if row.scope == "role" and row.start and row.end:
        return True
    return row.months is not None and durations(row.quote) == [row.months]


def _verified_duration(condition: Experience, relevant: list[Period]) -> Outcome:
    stated = [r for r in relevant if r.scope == "explicit_domain_total"]
    exact = {r.months for r in stated if not lower_bound_only(r.quote)}
    minimum = max((r.months for r in stated if lower_bound_only(r.quote)), default=0)
    roles = [r for r in relevant if r.scope == "role"]
    history = confirmed_months(roles)
    lower = max(history, minimum)
    if len(exact) > 1 or (exact and minimum > min(exact)):
        return unknown("Các tổng thời gian kinh nghiệm ghi trong CV chưa nhất quán.")
    note = _history_note(roles, history)
    if not exact:
        return _compare_minimum(condition, lower, note if history == lower else "")
    status, reason = _compare_total(condition, exact.pop(), lower)
    return status, " ".join(filter(None, (reason, note)))


def _compare_sources(condition: Experience, candidates: list[Period], groups: list[set[str]]) -> Outcome:
    scoped = [r for r in candidates if supports_period(groups, r)]
    direct = [r for r in scoped if r.relevance == "confirmed" and supports_environment(condition, r)]
    relevant = [r for r in direct if _duration_supported(r)]
    if relevant:
        status, reason = _verified_duration(condition, relevant)
        if groups and any(r.scope == "role" for r in candidates) and all(
                r.scope == "explicit_domain_total" for r in relevant):
            reason += " Mốc này dựa vào phần tổng quan. Lịch sử công việc chưa đủ để tính riêng."
        return status, reason
    if any(not supports_environment(condition, r) for r in scoped):
        return unknown("CV có nêu kinh nghiệm với công nghệ yêu cầu, nhưng chưa xác nhận thời gian "
                       "dùng đủ các công nghệ đó trên môi trường production.")
    if groups and candidates and not direct:
        return unknown(f"CV chưa gắn thời gian làm việc với đủ công nghệ trong yêu cầu “{condition.quote.rstrip('.')}”. "
                       "Cần nêu các công nghệ đã dùng trong cùng một công việc và thời gian thực hiện.")
    if direct:
        return unknown("Chưa xác minh được thời lượng hoặc mốc thời gian từ CV.")
    return unknown("Chưa tìm thấy bằng chứng về thời gian làm việc trong lĩnh vực yêu cầu.")


def experience(condition: Experience, records: list[Period]) -> Outcome:
    groups = technology_groups(condition)
    if not condition.operator or condition.months is None or not (condition.domain or groups):
        return unknown("JD chưa đủ thông tin để so sánh thời lượng kinh nghiệm.")
    if durations(condition.quote) != [condition.months]:
        return unknown("Chưa xác minh được mốc thời gian duy nhất trong JD.")
    candidates = [r for r in records if r.relevance != "unrelated"]
    return _compare_sources(condition, candidates, groups)


def language(condition: Language, records: list[LanguageScore]) -> Outcome:
    threshold = exam_rank(condition)
    exam = condition.exam
    scores = {exam_rank(r) for r in records if r.exam == exam}
    if threshold is None or len(scores) != 1 or None in scores:
        return unknown(f"Cần kết quả {exam} cùng chuẩn, rõ ràng và nhất quán với bằng chứng.")
    actual = next(r.level for r in records if r.exam == exam)
    met = COMPARE[condition.operator](scores.pop(), threshold)
    reason = f"CV ghi {exam} {actual}. JD yêu cầu {exam} {condition.operator} {condition.level}."
    return "met" if met else "not_met", reason


def evaluate(condition, records) -> Outcome:
    if isinstance(condition, Certification):
        return certification(condition, records)
    if isinstance(condition, Language):
        return language(condition, records)
    if isinstance(condition, AcademicStatus):
        return academic(condition, records)
    if isinstance(condition, Education):
        return education(condition, records)
    if isinstance(condition, GPA):
        return grade(condition, records)
    if isinstance(condition, Experience):
        return experience(condition, records)
    return unknown("Điều kiện này cần được đối chiếu thủ công.")
