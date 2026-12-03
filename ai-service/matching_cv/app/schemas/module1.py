"""Pydantic contract for matching_cv output consumed by skill_gap."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from matching_cv.app.schemas.gnn_inference import TaskMatch
from matching_cv.app.eligibility.models import EligibilityReport
from skill_gap.domain.models import ExtractedCVSkill, ExtractedJDSkill, MatchResult


class MatchPipelineRequest(BaseModel):
    analysis_id: Optional[str] = None
    cv_text: str
    jd_text: str


class Module1Output(BaseModel):
    eligibility: EligibilityReport | None = None
    semantic_similarity: Optional[float] = Field(default=None, ge=0, le=1)
    score_version: Optional[str] = None
    task_matches: List[TaskMatch] = Field(default_factory=list)
    per_skill_similarities: List[Dict[str, Any]] = Field(default_factory=list)
    dependency_summary: Optional[Dict[str, Any]] = None
    matcher_source: str = "EXTERNAL"
    cv_skills: List[ExtractedCVSkill] = Field(default_factory=list)
    jd_skills: List[ExtractedJDSkill] = Field(default_factory=list)
    match_results: List[MatchResult] = Field(default_factory=list)
