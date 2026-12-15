"""Batch estimation boundary preserving single-skill estimators used by baselines."""
from __future__ import annotations

from typing import TYPE_CHECKING

from skill_gap.domain.models import ExtractedCVSkill, JobBlock, ProficiencyResult, SpanMapping

if TYPE_CHECKING:
    from skill_gap.services.proficiency_estimator import ProficiencyEstimating


def estimate_proficiencies(
    estimator: ProficiencyEstimating, skills: list[ExtractedCVSkill],
    mappings: list[SpanMapping], job_blocks: list[JobBlock],
) -> list[ProficiencyResult]:
    if hasattr(estimator, "estimate_batch"):
        return estimator.estimate_batch(skills=skills, mappings=mappings, job_blocks=job_blocks)
    return [estimator.estimate(skill=s, mappings=mappings, job_blocks=job_blocks) for s in skills]
