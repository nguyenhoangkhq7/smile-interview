"""Quote-level checks for requirements that technology-name matching cannot establish."""
import re

from skill_gap.domain.models import SourceCheck
from skill_gap.services.jd_source_coverage import SourceBlock, source_blocks

ASYNC = r"bất đồng bộ|asynchron(?:ous|y)|\basync\b|completablefuture|executorservice"
JAVA = r"\bjava\b|completablefuture|executorservice"
ENGLISH = r"tiếng anh|english"
READ = r"đọc|tài liệu kỹ thuật|technical read|technical document|read.{0,20}document"
AVAILABILITY = r"(?:ngày|buổi)\s*/\s*tuần|days?\s*(?:/|per|a)\s*week"
FORMS = r"react hook form|reactiveforms|form validation|xử lý (?:biểu mẫu|form)|form handling"
_NEGATED = re.compile(r"chưa (?:biết|dùng|có|làm)|không (?:biết|có kinh nghiệm)|no experience|not familiar", re.I)


def has(text: str, *patterns: str) -> bool:
    return all(re.search(pattern, text, re.I) for pattern in patterns)


def _quote(lines, *patterns):
    return next((s for s in lines if has(s, *patterns) and not _NEGATED.search(s)), None)


def source_checks(jd: str, cv: str, *, blocks: list[SourceBlock] | None = None) -> list[SourceCheck]:
    source = blocks if blocks is not None else source_blocks(jd)
    active_blocks = [
        b.text for b in source
        if b.kind != "OPTIONAL" and not re.search(r"benefits|quyền lợi|about us", b.section, re.I)
    ]
    lines = [line.strip() for line in cv.splitlines() if line.strip()]
    checks = []
    for topic, jd_patterns, cv_patterns in (
        ("Xử lý bất đồng bộ trong Java", (ASYNC, JAVA), (ASYNC, JAVA)),
        ("Đọc tài liệu kỹ thuật tiếng Anh", (ENGLISH, READ), (ENGLISH, READ)),
        ("Lịch làm việc", (AVAILABILITY,), (AVAILABILITY,)),
        ("Xử lý biểu mẫu trong Angular", (r"\bangular\b", FORMS), (r"\bangular\b", FORMS)),
    ):
        quote = next((b for b in active_blocks if has(b, *jd_patterns)), None)
        if not quote:
            continue
        evidence = _quote(lines, *cv_patterns)
        status = "CV_EVIDENCE" if evidence and topic != "Lịch làm việc" else "NEEDS_VERIFICATION"
        if not evidence and topic == "Xử lý biểu mẫu trong Angular":
            evidence = _quote(lines, FORMS)
            status = "TRANSFERABLE" if evidence else "NEEDS_VERIFICATION"
        checks.append(SourceCheck(topic=topic, jd_quote=quote, cv_quote=evidence, status=status))
    return checks
