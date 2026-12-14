"""Opt-in depth policy. Reuse grounded task decisions before considering role defaults."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .depth import task_verb_depth
from .models import GroundedRequirement
from .policy_config import InterviewPolicy
from .seniority import RoleSeniority

Depth = Annotated[int, Field(strict=True, ge=1, le=4)]
_FALLBACK = {
    RoleSeniority.INTERN: 1,
    RoleSeniority.FRESHER: 2,
    RoleSeniority.JUNIOR: 2,
    RoleSeniority.MIDDLE: 3,
    RoleSeniority.SENIOR: 3,
}


class DepthDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    target_depth: Depth
    depth_basis: Literal["JD_SKILL_SCOPE", "TASK_INTERPRETATION", "TASK_HEURISTIC",
                         "SENIORITY_FALLBACK", "CONFIGURED_FALLBACK"]
    depth_rationale: str
    depth_evidence_spans: tuple[str, ...] = ()


def _grounded_depth(requirement: GroundedRequirement, task_depth: int | None) -> DepthDecision | None:
    if "jd_skill_depth" in requirement:
        return DepthDecision(target_depth=requirement["jd_skill_depth"], depth_basis="JD_SKILL_SCOPE",
                             depth_rationale="The JD specifies the skill threshold.",
                             depth_evidence_spans=tuple(requirement["jd_skill_quotes"]))
    if not requirement["has_task"]:
        return None
    if task_depth is not None:
        return DepthDecision(target_depth=task_depth, depth_basis="TASK_INTERPRETATION",
                             depth_rationale="Use the verified task minimum.",
                             depth_evidence_spans=tuple(requirement["jd_evidence_spans"]))
    if matched := task_verb_depth(requirement):
        return DepthDecision(target_depth=matched, depth_basis="TASK_HEURISTIC",
                             depth_rationale="The task specifies the required behavior.",
                             depth_evidence_spans=tuple(requirement["jd_evidence_spans"]))
    return None


def resolve_depth(requirement: GroundedRequirement, level: RoleSeniority, *,
                  task_depth: int | None = None, policy: InterviewPolicy | None = None) -> DepthDecision:
    """task_depth is the verified minimum from planning, not a CV or proficiency score."""
    if decision := _grounded_depth(requirement, task_depth):
        return decision
    if level == RoleSeniority.UNKNOWN:
        return DepthDecision(target_depth=(policy or InterviewPolicy()).fallback_depth,
                             depth_basis="CONFIGURED_FALLBACK", depth_rationale="No task or level specified.")
    return DepthDecision(target_depth=_FALLBACK[level], depth_basis="SENIORITY_FALLBACK",
                         depth_rationale=f"No specific behavior. Use the {level.value} default.")
