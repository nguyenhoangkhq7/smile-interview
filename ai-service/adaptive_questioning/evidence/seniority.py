"""Resolve the target role from hiring signals only, independently of CV seniority."""
import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from .jd_experience import required_experience


class RoleSeniority(str, Enum):
    INTERN = "INTERN"
    FRESHER = "FRESHER"
    JUNIOR = "JUNIOR"
    MIDDLE = "MIDDLE"
    SENIOR = "SENIOR"
    UNKNOWN = "UNKNOWN"


class SeniorityInput(BaseModel):
    role_title: str = ""
    jd: str = ""


class SeniorityDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    target_seniority: RoleSeniority
    source: Literal["USER_CONFIRMED", "ROLE_TITLE", "JD", "CONFLICT", "UNSUPPORTED", "UNKNOWN"]
    evidence: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_source(self):
        unresolved = self.source in {"CONFLICT", "UNSUPPORTED", "UNKNOWN"}
        if unresolved != (self.target_seniority == RoleSeniority.UNKNOWN):
            raise ValueError("Unresolved seniority must use UNKNOWN")
        if self.source not in {"USER_CONFIRMED", "UNKNOWN"} and not any(s.strip() for s in self.evidence):
            raise ValueError("A hiring signal requires a source excerpt")
        return self


_LEVELS = {
    RoleSeniority.INTERN: r"intern(?:ship)?|thực tập(?: sinh)?",
    RoleSeniority.FRESHER: r"fresher|new[\s-]+grad(?:uate)?|mới tốt nghiệp",
    RoleSeniority.JUNIOR: r"junior|jr",
    RoleSeniority.MIDDLE: r"middle|mid(?:dle)?[\s-]+level|mid",
    RoleSeniority.SENIOR: r"senior|sr",
}
_UNSUPPORTED = re.compile(r"\b(?:lead|principal|staff (?:software )?engineer|trưởng nhóm)\b", re.I)
# Only read headings and hiring statements, never the responsibilities of colleagues.
_HIRING = re.compile(
    r"^\s*(?:(?:job title|position|role|seniority|level|vị trí(?: tuyển dụng)?|cấp (?:độ|bậc))\s*[:\-–]"
    r"|(?:tuyển(?: dụng)?|cần tuyển|we are hiring|hiring|we are looking for)\s+"
    r"|(?:vị trí|cấp bậc|cấp độ|level|seniority)\s+(?=intern|fresher|junior|middle|mid|senior|lead))", re.I)
_COLLEAGUE = re.compile(
    r"\b(?:work(?:ing)? with|mentored by|reports? to|mentor(?:ing)?|collaborate with|"
    r"làm việc (?:cùng|với)|hỗ trợ|phối hợp|báo cáo|hướng dẫn|được hướng dẫn)\b", re.I)
_TITLE = re.compile(r"\b(?:developer|engineer|analyst|designer|tester|lập trình viên|kỹ sư)\b", re.I)


def _signals(text: str) -> set[RoleSeniority]:
    return {level for level, aliases in _LEVELS.items() if re.search(rf"\b(?:{aliases})\b", text, re.I)}


def _hiring_lines(jd: str) -> tuple[str, ...]:
    lines = []
    for index, line in enumerate(jd.strip().splitlines()):
        heading = line.strip().lstrip("-*• ").strip()
        if not (_HIRING.match(heading) or (index == 0 and _TITLE.search(heading)
                                           and len(heading) <= 100 and not heading.endswith("."))):
            continue
        excerpt = _COLLEAGUE.split(heading, maxsplit=1)[0].strip()
        if _signals(excerpt) or _UNSUPPORTED.search(excerpt):
            lines.append(excerpt)
    return tuple(dict.fromkeys(lines))


def _experience_level(years: float) -> RoleSeniority:
    if years < 1:
        return RoleSeniority.FRESHER
    if years < 3:
        return RoleSeniority.JUNIOR
    if years < 5:
        return RoleSeniority.MIDDLE
    return RoleSeniority.SENIOR


def resolve_seniority(role_title: str, jd: str = "", confirmed: RoleSeniority | None = None) -> SeniorityDecision:
    if confirmed is not None and confirmed != RoleSeniority.UNKNOWN:
        return SeniorityDecision(target_seniority=confirmed, source="USER_CONFIRMED")
    title = _COLLEAGUE.split(role_title, maxsplit=1)[0].strip()
    title_levels = _signals(title)
    evidence = ((title,) if title_levels or _UNSUPPORTED.search(title) else ()) + _hiring_lines(jd)
    if not evidence and (requirement := required_experience(jd)):
        years, excerpt = requirement
        return SeniorityDecision(target_seniority=_experience_level(years), source="JD", evidence=(excerpt,))
    levels = {level for line in evidence for level in _signals(line)}
    if any(_UNSUPPORTED.search(line) for line in evidence):
        return SeniorityDecision(target_seniority=RoleSeniority.UNKNOWN, source="UNSUPPORTED", evidence=evidence)
    if len(levels) != 1:
        return SeniorityDecision(target_seniority=RoleSeniority.UNKNOWN, source="CONFLICT" if levels else "UNKNOWN",
                                 evidence=evidence)
    return SeniorityDecision(target_seniority=levels.pop(), source="ROLE_TITLE" if title_levels else "JD",
                             evidence=evidence)
