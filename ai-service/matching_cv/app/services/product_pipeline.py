"""Product entry point preserving the existing research pipeline interface."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .pipeline_orchestrator import PipelineOrchestrator
    from matching_cv.app.schemas.pipeline import PipelineAnalyzeResponse


async def run_product_pipeline(
    pipeline: PipelineOrchestrator, cv_text: str, jd_text: str, *, include_compatibility_score: bool = False,
) -> PipelineAnalyzeResponse:
    return await pipeline.execute_pipeline(
        cv_file=None,
        jd_file=None,
        cv_text=cv_text,
        jd_text=jd_text,
        enable_skill_importance=True,
        include_compatibility_score=include_compatibility_score,
        encode_evidences_and_requirements=False,
        build_public_context_only=True,
    )
