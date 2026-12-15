"""
Linear + 2-branch concurrent Skill-Gap Detection pipeline (zero LangGraph dependency):
  (segment_cv || parse_jd) -> estimate_proficiencies -> detect_gaps -> compare_task_evidence
"""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import logging
from typing import List, Optional, Tuple

from app.ai_runtime import active as active_runtime
from app.analysis_progress import Phase, Step, report_step
from app.stage_checkpoint import StageCheckpointStore
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import LLMClient
from skill_gap.adapters.proficiency import estimate_proficiencies
from skill_gap.domain.models import (
    ExtractedCVSkill,
    ExtractedJDSkill,
    JD_DUTIES_SKILL_ID,
    JD_DUTIES_SKILL_NAME,
    JDParserOutput,
    MatchResult,
    ProficiencyResult,
    SegmenterOutput,
    SkillGapReportSummary,
    SkillGapResult,
)
from skill_gap.services.gap_detector import GapDetector
from skill_gap.services.jd_source_coverage import (
    SourceBlock,
    optional_skill_ids,
    parse_jd_requirements,
    source_blocks,
)
from skill_gap.services.proficiency_estimator import ProficiencyEstimating, ProficiencyEstimator
from skill_gap.services.resume_segmenter import ResumeSegmenter, named_project_passages
from skill_gap.services.source_checks import source_checks
from skill_gap.services.task_evidence import compare_task_evidence

logger = logging.getLogger(__name__)


class SkillGapWorkflow:
    """
    Production Skill-Gap pipeline:
      1. Parallel branch 1A (ResumeSegmenter) || 1B (Single-pass JD source audit + required_level)
      2. Fan-in: Batched ProficiencyEstimator (per-request cache, 0 singleton leak)
      3. Deterministic GapDetector + optional weight zeroing + project context attachment
      4. Grounded CV task evidence verification (passage-ID checked)
    """

    def __init__(
        self,
        llm_client: LLMClient,
        config: Optional[AppConfig] = None,
        segmenter: Optional[ResumeSegmenter] = None,
        estimator: Optional[ProficiencyEstimating] = None,
        gap_detector: Optional[GapDetector] = None,
        checkpoint_store: Optional[StageCheckpointStore] = None,
    ) -> None:
        self.llm_client = llm_client
        self.config = config or AppConfig()
        self.segmenter = segmenter or ResumeSegmenter(self.llm_client, self.config)
        self.estimator = estimator or ProficiencyEstimator(self.llm_client, self.config)
        self.gap_detector = gap_detector or GapDetector(self.config)
        self.checkpoint_store = checkpoint_store

    def _filter_active_cv_skills(
        self,
        cv_skills: List[ExtractedCVSkill],
        match_results: List[MatchResult],
    ) -> List[ExtractedCVSkill]:
        if not match_results:
            return cv_skills
        floor_tau = self.config.thresholds.floor_threshold
        active_ids = {
            m.matched_cv_skill_id
            for m in match_results
            if m.matched_cv_skill_id not in ("", "none")
            and (m.has_verified_equivalence or m.soft_match >= floor_tau)
        }
        return [s for s in cv_skills if s.skill_id in active_ids]

    def _segment_cv(self, cv_text: str, active_cv_skills: List[ExtractedCVSkill]) -> SegmenterOutput:
        cache_parts = (
            active_runtime.get().revision,
            cv_text,
            [(s.skill_id, tuple(s.evidence_spans)) for s in active_cv_skills],
        )
        if self.checkpoint_store is not None:
            cached = self.checkpoint_store.get("skill_gap.segment_cv", *cache_parts)
            if cached is not None:
                return cached
        output = self.segmenter.segment(cv_text=cv_text, cv_skills=active_cv_skills)
        if self.checkpoint_store is not None and not output.degraded:
            self.checkpoint_store.put("skill_gap.segment_cv", output, *cache_parts)
        return output

    def _parse_jd(
        self,
        jd_text: str,
        jd_skills: List[ExtractedJDSkill],
        blocks: list[SourceBlock],
    ) -> JDParserOutput:
        cache_parts = (
            9,  # Single-pass JD source audit + required_level contract version
            active_runtime.get().revision,
            jd_text,
            [(s.skill_id, s.skill_name, tuple(s.evidence_spans)) for s in jd_skills],
        )
        if self.checkpoint_store is not None:
            cached = self.checkpoint_store.get("skill_gap.parse_jd", *cache_parts)
            if cached is not None:
                return cached
        output = parse_jd_requirements(self.llm_client, jd_text, jd_skills, blocks=blocks)
        if self.checkpoint_store is not None and not output.degraded:
            self.checkpoint_store.put("skill_gap.parse_jd", output, *cache_parts)
        return output

    def _estimate_proficiencies(
        self,
        active_cv_skills: List[ExtractedCVSkill],
        segment_output: SegmenterOutput,
    ) -> List[ProficiencyResult]:
        report_step(Phase.SKILL_GAPS, Step.ESTIMATE_PROFICIENCY)
        if not active_cv_skills:
            return []
        return estimate_proficiencies(
            self.estimator, active_cv_skills, segment_output.span_mappings, segment_output.job_blocks,
        )

    def _detect_gaps(
        self,
        *,
        cv_text: str,
        jd_text: str,
        cv_skills: List[ExtractedCVSkill],
        jd_skills: List[ExtractedJDSkill],
        match_results: List[MatchResult],
        segment_output: SegmenterOutput,
        jd_parser_output: JDParserOutput,
        proficiencies: List[ProficiencyResult],
        blocks: list[SourceBlock],
    ) -> List[SkillGapResult]:
        report_step(Phase.SKILL_GAPS, Step.DETECT_GAPS)
        upstream_degraded = bool(segment_output.degraded or jd_parser_output.degraded)
        upstream_flags = list(segment_output.flags) + list(jd_parser_output.flags)

        matches = list(match_results)
        preferences = optional_skill_ids(jd_text, jd_skills, blocks=blocks)
        if preferences and any(m.w_j > 0 and m.jd_skill_id not in preferences for m in matches):
            matches = [m.model_copy(update={"w_j": 0.0}) if m.jd_skill_id in preferences else m for m in matches]
        if (
            any(req.jd_skill_id == JD_DUTIES_SKILL_ID for req in jd_parser_output.requirements)
            and not any(match.jd_skill_id == JD_DUTIES_SKILL_ID for match in matches)
        ):
            matches = [
                *matches,
                MatchResult(jd_skill_id=JD_DUTIES_SKILL_ID, matched_cv_skill_id="none", w_j=0, soft_match=0),
            ]

        gap_results = self.gap_detector.detect(
            requirements=jd_parser_output.requirements,
            proficiencies=proficiencies,
            matches=matches,
            cv_skills=cv_skills,
            job_blocks=segment_output.job_blocks,
            span_mappings=segment_output.span_mappings,
            upstream_degraded=upstream_degraded,
            upstream_flags=upstream_flags,
        )

        jd_skill_map = {skill.skill_id: skill for skill in jd_skills}
        cv_skill_map = {skill.skill_id: skill for skill in cv_skills}
        projects = named_project_passages(cv_text)
        for result in gap_results:
            jd_skill = jd_skill_map.get(result.jd_skill_id)
            cv_skill = cv_skill_map.get(result.matched_cv_skill_id)
            if jd_skill and not result.job_tasks:
                result.jd_evidence_spans = list(jd_skill.evidence_spans)
            result.jd_skill_name = JD_DUTIES_SKILL_NAME if result.jd_skill_id == JD_DUTIES_SKILL_ID else (
                jd_skill.skill_name if jd_skill else None
            )
            result.matched_cv_skill_name = cv_skill.skill_name if cv_skill else None
            if cv_skill:
                spans = [" ".join(span.casefold().split()) for span in cv_skill.evidence_spans if span.strip()]
                titles = [
                    name for name, passage in projects.items()
                    if any(span in passage or name.casefold() in span for span in spans)
                ]
                if titles:
                    previous = result.context_job
                    parts = [previous] if previous and previous != "Kỹ năng khác (Không thuộc dự án cụ thể)" else []
                    result.context_job = " | ".join([*parts, *("Dự án " + name for name in titles)])
        return gap_results

    def run_pipeline_with_report(
        self,
        cv_text: str,
        jd_text: str,
        cv_skills: List[ExtractedCVSkill],
        jd_skills: List[ExtractedJDSkill],
        match_results: List[MatchResult],
        analysis_id: Optional[str] = None,
    ) -> Tuple[List[SkillGapResult], SkillGapReportSummary]:
        """Compatibility entry point; the API owns the analysis identifier."""
        return self._run_analysis(cv_text, jd_text, cv_skills, jd_skills, match_results)

    def _run_analysis(
        self,
        cv_text: str,
        jd_text: str,
        cv_skills: List[ExtractedCVSkill],
        jd_skills: List[ExtractedJDSkill],
        match_results: List[MatchResult],
    ) -> Tuple[List[SkillGapResult], SkillGapReportSummary]:
        report_step(Phase.SKILL_GAPS, Step.PREPARE_EVIDENCE)

        # Compute shared deterministic structures ONCE per request.
        active_cv_skills = self._filter_active_cv_skills(cv_skills, match_results)
        blocks = source_blocks(jd_text)

        with ThreadPoolExecutor(max_workers=2) as pool:
            seg_future = pool.submit(copy_context().run, self._segment_cv, cv_text, active_cv_skills)
            jd_future = pool.submit(copy_context().run, self._parse_jd, jd_text, jd_skills, blocks)
            segment_output = seg_future.result()
            jd_parser_output = jd_future.result()

        proficiencies = self._estimate_proficiencies(active_cv_skills, segment_output)
        gap_results = self._detect_gaps(
            cv_text=cv_text,
            jd_text=jd_text,
            cv_skills=cv_skills,
            jd_skills=jd_skills,
            match_results=match_results,
            segment_output=segment_output,
            jd_parser_output=jd_parser_output,
            proficiencies=proficiencies,
            blocks=blocks,
        )

        evidence_unavailable = (
            getattr(type(self.llm_client), "supports_task_evidence", False) is True
            and compare_task_evidence(self.llm_client, cv_text, gap_results)
        )
        degraded = bool(
            segment_output.degraded
            or jd_parser_output.degraded
            or segment_output.flags
            or jd_parser_output.flags
            or any(g.degraded for g in gap_results)
            or evidence_unavailable
        )
        if degraded:
            logger.warning(
                "Skill gap analysis degraded: resume_segmentation=%s jd_parsing=%s proficiency_skills=%d",
                bool(segment_output.degraded or segment_output.flags),
                bool(jd_parser_output.degraded or jd_parser_output.flags),
                sum(result.degraded for result in proficiencies),
            )

        checks = source_checks(jd_text, cv_text, blocks=blocks)
        return gap_results, SkillGapReportSummary(degraded=degraded, cv_skills=cv_skills, source_checks=checks)

    def run_pipeline(
        self,
        cv_text: str,
        jd_text: str,
        cv_skills: List[ExtractedCVSkill],
        jd_skills: List[ExtractedJDSkill],
        match_results: List[MatchResult],
    ) -> List[SkillGapResult]:
        results, _ = self.run_pipeline_with_report(cv_text, jd_text, cv_skills, jd_skills, match_results)
        return results
