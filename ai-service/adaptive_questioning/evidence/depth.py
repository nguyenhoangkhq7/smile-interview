"""Unified L1–L4 depth policy for planning, generation, routing, and judging."""
import re
from collections.abc import Callable, Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from skill_gap.services.jd_source_coverage import SourceBlock, source_blocks
from .models import Depth, GroundedRequirement
from .policy_config import InterviewPolicy
from .seniority import RoleSeniority

DEPTH_DEFINITIONS = {
    1: "Foundation: recognize, define and explain fundamental concepts",
    2: "Application: independently apply a concept to a concrete bounded task",
    3: "Analysis & Problem Solving: investigate causes, debug and reason through alternatives",
    4: "Design & Trade-offs: design a solution, evaluate constraints and technical trade-offs",
}

DEPTH_PATTERNS: dict[str, int] = {
    r"\b(design|architect|trade.?offs?)\b|thiết kế|đánh đổi": 4,
    r"\b(debug|diagnos\w*|analy[sz]\w*|optimi[sz]\w*|troubleshoot\w*)\b|phân tích|chẩn đoán|tối ưu": 3,
    r"\b(write|implement|build|use|apply|develop|execute)\b|viết|triển khai|sử dụng|vận dụng|áp dụng": 2,
    r"\b(explain|define|describe|identify)\b|giải thích|định nghĩa|mô tả": 1,
}

_SENIORITY_FALLBACK = {
    RoleSeniority.INTERN: 1,
    RoleSeniority.FRESHER: 2,
    RoleSeniority.JUNIOR: 2,
    RoleSeniority.MIDDLE: 3,
    RoleSeniority.SENIOR: 3,
}

_FAMILIARITY = re.compile(
    r"kiến thức|hiểu biết|nắm (?:được )?(?:cơ bản|khái niệm)|đã tìm hiểu|"
    r"\b(?:knowledge of|understanding of|familiar(?:ity)? with|awareness of|exposure to)\b", re.I,
)
_APPLICATION = re.compile(
    r"(?:có khả năng|biết cách|biết|từng|thành thạo)\s+(?:thực hiện|sử dụng|viết|xây dựng)|"
    r"\b(?:(?:able to|ability to) (?:use|write|build|implement)|experience (?:using|implementing|writing))\b", re.I,
)
_ADVANCED_SCOPE = re.compile(
    r"chuyên sâu|nâng cao|thành thạo|đánh đổi|kiến trúc sư|"
    r"\b(?:advanced|expert|in.depth|trade.offs?|architect|troubleshoot)\b", re.I,
)


class DepthProvenanceError(ValueError):
    """A drafted depth citation does not occur in the requirement's sources."""


class DepthDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    target_depth: Depth
    depth_basis: Literal[
        "JD_SKILL_SCOPE", "TASK_INTERPRETATION", "TASK_HEURISTIC",
        "SENIORITY_FALLBACK", "CONFIGURED_FALLBACK",
    ]
    depth_rationale: str
    depth_evidence_spans: tuple[str, ...] = ()


def scope_skill_requirement(req: GroundedRequirement, name: str) -> None:
    """Resolve a skill-only row to its own JD qualification while keeping alternatives intact."""
    _scope_skill_requirement(req, name, source_blocks)


def _scope_skill_requirement(
    req: GroundedRequirement, name: str, parse_blocks: Callable[[str], Iterable[SourceBlock]],
) -> None:
    names = {name, req["skill_id"], req["skill_id"].replace("-", " ").replace("_", " ")} - {""}
    topic = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(value) for value in names) + r")(?!\w)", re.I)
    blocks = [
        block for span in req["jd_evidence_spans"] for block in parse_blocks(span)
        if topic.search(block.text)
    ]
    if not blocks:
        return
    core = [block for block in blocks if block.kind != "OPTIONAL"]
    levels: dict[str, int] = {}
    for block in core or blocks:
        if _ADVANCED_SCOPE.search(block.text):
            return
        foundation = _FAMILIARITY.search(block.text)
        applied = _APPLICATION.search(block.text)
        if foundation and (not applied or re.search(r"\b(?:hoặc|or)\b", block.text, re.I)):
            levels[block.text] = 1
        elif applied:
            levels[block.text] = 2
        else:
            return
    if len(set(levels.values())) == 1:
        quote = next(iter(levels))
        req["description"] = quote
        req["jd_skill_depth"] = levels[quote]
        req["jd_skill_quotes"] = list(levels)
        foundation_match = re.fullmatch(
            r"(?:có (?:kiến thức(?: cơ bản)?|hiểu biết(?: cơ bản)?)(?: về)? |(?:basic )?(?:knowledge|understanding) of )"
            + re.escape(name) + r"(?: và các bước (?P<process>[^;.!?]+))?[.]?",
            quote, re.I,
        )
        if levels[quote] == 1 and len(levels) == 1 and foundation_match:
            req["foundation_topic"] = name
            if process := foundation_match.group("process"):
                req["foundation_process"] = process
        if not core:
            req["requirement_kind"] = "OPTIONAL"


def foundation_target(topic: str, process: str | None = None) -> str:
    if process:
        return f"Giải thích được vai trò của {topic} và mô tả được các bước {process}."
    return f"Giải thích đúng một khái niệm cơ bản về {topic} hoặc nêu đúng mục đích của nó."


def task_verb_depth(requirement: GroundedRequirement) -> int | None:
    if not requirement["has_task"]:
        return None
    return max(
        (depth for pattern, depth in DEPTH_PATTERNS.items()
         if re.search(pattern, requirement["description"], re.IGNORECASE)),
        default=None,
    )


def resolve_depth(
    requirement: GroundedRequirement,
    level: RoleSeniority,
    *,
    task_depth: int | None = None,
    task_rationale: str = "",
    policy: InterviewPolicy | None = None,
) -> DepthDecision:
    """Single source of truth for target depth across Stage 2 blueprint creation."""
    if "jd_skill_depth" in requirement:
        d = requirement["jd_skill_depth"]
        return DepthDecision(
            target_depth=d,
            depth_basis="JD_SKILL_SCOPE",
            depth_rationale="JD chấp nhận mức hiểu biết về kỹ năng." if d == 1 else "JD yêu cầu biết thực hiện thao tác đã nêu.",
            depth_evidence_spans=tuple(requirement["jd_skill_quotes"]),
        )
    if requirement["has_task"]:
        if task_depth is not None:
            return DepthDecision(
                target_depth=task_depth,
                depth_basis="TASK_INTERPRETATION",
                depth_rationale=task_rationale.strip() or "Theo hành vi cốt lõi của nhiệm vụ trong JD.",
                depth_evidence_spans=tuple(requirement["jd_evidence_spans"]),
            )
        if matched := task_verb_depth(requirement):
            return DepthDecision(
                target_depth=matched,
                depth_basis="TASK_HEURISTIC",
                depth_rationale="Theo động từ hành vi trong nhiệm vụ JD.",
                depth_evidence_spans=tuple(requirement["jd_evidence_spans"]),
            )
    if level == RoleSeniority.UNKNOWN:
        return DepthDecision(
            target_depth=(policy or InterviewPolicy()).fallback_depth,
            depth_basis="CONFIGURED_FALLBACK",
            depth_rationale="Không nêu hành vi hay cấp độ cụ thể; áp dụng mức mặc định.",
        )
    return DepthDecision(
        target_depth=_SENIORITY_FALLBACK[level],
        depth_basis="SENIORITY_FALLBACK",
        depth_rationale=f"Không nêu hành vi cụ thể; áp dụng mức mặc định cho {level.value}.",
    )
