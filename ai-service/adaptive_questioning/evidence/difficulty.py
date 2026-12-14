"""Version one 3-tier complexity policy (D1 Basic, D2 Standard, D3 Advanced).

Stored in the existing integer difficulty field (1..5) for backward compatibility
with published V10/V11 records; new calibrated blueprints use the 3 distinct tiers 1..3.
"""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .seniority import RoleSeniority

Difficulty = Annotated[int, Field(strict=True, ge=1, le=5)]
MAX_CALIBRATED_DIFFICULTY = 3
DifficultyBasis = Literal["ROLE_SENIORITY", "UNKNOWN_FALLBACK", "JD_CONSTRAINT"]

TIER_LABELS = {
    1: "Cơ bản",
    2: "Chuẩn thực tế",
    3: "Nâng cao",
}

_BASE = {
    RoleSeniority.INTERN: 1,
    RoleSeniority.FRESHER: 1,
    RoleSeniority.JUNIOR: 2,
    RoleSeniority.MIDDLE: 2,
    RoleSeniority.SENIOR: 3,
    RoleSeniority.UNKNOWN: 2,
}

_BASIC_ONLY = re.compile(
    r"^(?:chỉ (?:cần|yêu cầu) (?:có )?(?:kiến thức|hiểu biết|khái niệm) cơ bản (?:về )?"
    r"|only basic (?:knowledge|understanding) of )[\w.+# /-]+[.]?$", re.I)
_COMPOUND = re.compile(r"\b(?:và|hoặc|nhưng|and|or|but)\b", re.I)
_MULTIPLE_COMPONENTS = re.compile(
    r"\b(?:tự (?:xử lý|phân tích) (?:lỗi )?(?:giữa |trên )?nhiều thành phần tương tác"
    r"|independently (?:diagnose|handle) (?:issues across )?multiple interacting components)\b", re.I)


class DifficultyLimit(BaseModel):
    """Validated bounds supplied by the task interpreter for one scoped requirement."""
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)
    minimum: Difficulty = 1
    maximum: Difficulty = MAX_CALIBRATED_DIFFICULTY
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_range(self):
        if self.minimum > self.maximum:
            raise ValueError("Conflicting JD difficulty bounds")
        return self


class DifficultyDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    target_difficulty: Difficulty
    difficulty_basis: DifficultyBasis
    difficulty_rationale: str
    difficulty_evidence_spans: tuple[str, ...] = ()


def feasible_difficulty(depth: int, difficulty: int) -> int:
    """Constrain cognitive depth and situation complexity to the natural feasible domain.

    Pure conceptual explanation (L1) naturally spans Basic (D1) and Multi-rule/Mechanism (D2);
    forcing L1 + D3 (conflicting constraints/coupled states) causes drift into L3/L4.
    """
    clamped = min(MAX_CALIBRATED_DIFFICULTY, max(1, difficulty))
    if depth == 1:
        return min(clamped, 2)
    return clamped


def _scope_limits(scope: str) -> tuple[DifficultyLimit, ...]:
    if _BASIC_ONLY.fullmatch(scope) and not _COMPOUND.search(scope):
        return (DifficultyLimit(maximum=1, quote=scope),)
    if _MULTIPLE_COMPONENTS.match(scope):
        return (DifficultyLimit(minimum=3, maximum=MAX_CALIBRATED_DIFFICULTY, quote=scope),)
    return ()


def resolve_difficulty(level: RoleSeniority, scope: str = "",
                       limits: tuple[DifficultyLimit, ...] = ()) -> DifficultyDecision:
    """Scope is one verified JD clause, never the entire job description."""
    bounds = _scope_limits(scope.strip()) + limits
    if any(bound.quote not in scope for bound in bounds):
        raise ValueError("Difficulty restrictions must quote the scoped JD requirement")
    minimum = max((min(bound.minimum, MAX_CALIBRATED_DIFFICULTY) for bound in bounds), default=1)
    maximum = min((min(bound.maximum, MAX_CALIBRATED_DIFFICULTY) for bound in bounds), default=MAX_CALIBRATED_DIFFICULTY)
    if minimum > maximum:
        raise ValueError("Conflicting JD difficulty bounds, split or review the requirement")
    base = _BASE[level]
    target = min(maximum, max(minimum, base))
    basis = "UNKNOWN_FALLBACK" if level == RoleSeniority.UNKNOWN else "ROLE_SENIORITY"
    return DifficultyDecision(
        target_difficulty=target,
        difficulty_basis="JD_CONSTRAINT" if target != base else basis,
        difficulty_rationale=f"{level.value} mặc định D{base} ({TIER_LABELS[base]}). Phạm vi JD cho phép D{minimum}–D{maximum}.",
        difficulty_evidence_spans=tuple(dict.fromkeys(bound.quote for bound in bounds)),
    )
