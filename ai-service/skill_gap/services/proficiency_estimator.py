import datetime
import json
import logging
from collections import defaultdict
from typing import Dict, List, Optional, Protocol, Tuple

from pydantic import BaseModel

from app.provider_routing import ProviderUnavailable
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import LLMClient
from skill_gap.domain.enums import RichnessLabel, SeniorityLevel
from skill_gap.domain.models import (
    ExtractedCVSkill,
    JobBlock,
    ProficiencyResult,
    SpanMapping,
    SpanRichness,
    UNASSIGNED_JOB_ID,
)

logger = logging.getLogger(__name__)


class ProficiencyEstimating(Protocol):
    def estimate(
        self,
        skill: ExtractedCVSkill,
        mappings: List[SpanMapping],
        job_blocks: List[JobBlock],
    ) -> ProficiencyResult:
        ...


class SpanAnalysisList(BaseModel):
    analyses: List[SpanRichness]


class ProficiencyEstimator:
    """
    Deterministic candidate proficiency estimator (P_CV):
    1. Cumulative effective experience: Duration * Seniority Multiplier * Context Density.
    2. Month-level interval union preventing double counting across overlapping jobs.
    3. Non-penalizing recency flag (> recency_years_threshold).
    4. Per-request batched span richness classification (no unbounded singleton cache).
    """

    def __init__(self, llm_client: LLMClient, config: Optional[AppConfig] = None):
        self.llm_client = llm_client
        self.config = config or AppConfig()

    def _get_reference_date(self) -> datetime.date:
        ref_str = self.config.get_reference_date()
        try:
            return datetime.datetime.strptime(ref_str, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("reference_date must use YYYY-MM-DD") from exc

    def _parse_date(self, date_str: Optional[str], ref_date: datetime.date, flags: List[str]) -> datetime.date:
        if not date_str:
            return ref_date
        try:
            return datetime.datetime.strptime(date_str, "%Y-%m").date()
        except ValueError:
            flags.append(f"invalid_date_fallback:{date_str}")
            return ref_date

    def _classify_spans(self, skill_ids: str, spans: List[str]) -> Dict[str, SpanRichness]:
        by_id = {f"span_{i}": span for i, span in enumerate(spans, 1)}
        spans_json = json.dumps(by_id, ensure_ascii=False)
        if getattr(type(self.llm_client), "supports_typed_dspy", False) is True:
            output = self.llm_client.analyze_span_richness(skill_ids, spans_json)
        else:
            output = self.llm_client.complete(
                f'Analyze CV evidence for skill "{skill_ids}". Label concrete project work RICH_CONTEXT, '
                "bare keywords or generic claims LIST_ONLY, and unclear or peripheral work AMBIGUOUS. "
                "Return one analysis per input ID and set the span field to that ID.\n\n"
                f"Spans:\n{spans_json}",
                SpanAnalysisList,
            )
        by_quote = {" ".join(span.split()): span for span in spans}
        labels = defaultdict(set)
        for entry in output.analyses:
            source = by_id.get(entry.span) or by_quote.get(" ".join(entry.span.split()))
            if source is not None:
                labels[source].add(entry.richness_label)
        return {
            span: SpanRichness(span=span, richness_label=next(iter(values)))
            for span, values in labels.items() if len(values) == 1
        }

    def _request_richness(self, skill_ids: str, spans: List[str]) -> Dict[str, SpanRichness]:
        analyses = self._classify_spans(skill_ids, spans)
        pending = [span for span in spans if span not in analyses]
        if pending:
            try:
                analyses.update(self._classify_spans(skill_ids, pending))
            except ProviderUnavailable:
                raise
            except Exception as error:
                logger.warning("Richness retry failed for %d CV spans (%s)", len(pending), type(error).__name__)
        return analyses

    def _analyze_span_richness(
        self,
        skill: ExtractedCVSkill,
        skill_mappings: List[SpanMapping],
        span_cache: Optional[Dict[str, SpanRichness]] = None,
        degraded_spans: Optional[set[str]] = None,
    ) -> Tuple[List[SpanRichness], bool]:
        spans_to_analyze = [m.span for m in skill_mappings if m.job_id != UNASSIGNED_JOB_ID]
        unassigned_spans = [m.span for m in skill_mappings if m.job_id == UNASSIGNED_JOB_ID]

        pre_analyzed = [
            SpanRichness(span=s, richness_label=RichnessLabel.LIST_ONLY)
            for s in unassigned_spans
        ]
        if not spans_to_analyze:
            return pre_analyzed, False

        cache = span_cache if span_cache is not None else {}
        degraded = degraded_spans if degraded_spans is not None else set()
        cached = [cache[s] for s in spans_to_analyze if s in cache]
        uncached = [s for s in spans_to_analyze if s not in cache]

        if not uncached:
            return pre_analyzed + cached, any(s in degraded for s in spans_to_analyze)

        try:
            by_span = self._request_richness(skill.skill_id, uncached)
        except ProviderUnavailable:
            raise
        except Exception:
            by_span = {}

        matched: List[SpanRichness] = []
        for s in uncached:
            if s in by_span:
                cache[s] = by_span[s]
            else:
                degraded.add(s)
                cache[s] = SpanRichness(span=s, richness_label=RichnessLabel.LIST_ONLY)
            matched.append(cache[s])
        return pre_analyzed + cached + matched, any(s in degraded for s in spans_to_analyze)

    def estimate_batch(
        self,
        skills: List[ExtractedCVSkill],
        mappings: List[SpanMapping],
        job_blocks: List[JobBlock],
    ) -> List[ProficiencyResult]:
        if not skills:
            return []

        assigned_spans_set = {m.span for m in mappings if m.job_id != UNASSIGNED_JOB_ID}
        unique_spans: List[str] = []
        seen: set[str] = set()
        for sk in skills:
            for sp in sk.evidence_spans:
                if sp in assigned_spans_set and sp not in seen:
                    seen.add(sp)
                    unique_spans.append(sp)

        # Request-scoped cache: prevents unbounded memory growth and cross-candidate contamination.
        request_cache: Dict[str, SpanRichness] = {}
        degraded_spans: set[str] = set()

        if unique_spans:
            skill_ids_str = ", ".join(s.skill_id for s in skills)
            try:
                by_span = self._request_richness(skill_ids_str, unique_spans)
            except ProviderUnavailable:
                raise
            except Exception:
                by_span = {}
            for sp in unique_spans:
                if sp in by_span:
                    request_cache[sp] = by_span[sp]
                else:
                    degraded_spans.add(sp)
                    request_cache[sp] = SpanRichness(span=sp, richness_label=RichnessLabel.LIST_ONLY)

        return [
            self.estimate(
                skill=sk,
                mappings=mappings,
                job_blocks=job_blocks,
                span_cache=request_cache,
                degraded_spans=degraded_spans,
            )
            for sk in skills
        ]

    def _calculate_effective_months(
        self,
        skill_mappings: List[SpanMapping],
        jobs_dict: Dict[str, JobBlock],
        span_analyses: List[SpanRichness],
        ref_date: datetime.date,
        flags: List[str],
    ) -> Tuple[float, Optional[datetime.date]]:
        analysis_map = {a.span: a.richness_label for a in span_analyses}
        job_span_map: Dict[str, List[str]] = {}
        for m in skill_mappings:
            if m.job_id != UNASSIGNED_JOB_ID:
                job_span_map.setdefault(m.job_id, []).append(m.span)

        if not job_span_map:
            return 6.0, None

        month_weight_map: Dict[Tuple[int, int], float] = {}
        latest_end_date: Optional[datetime.date] = None

        for j_id, spans in job_span_map.items():
            job = jobs_dict.get(j_id)
            if not job or not job.start_date:
                continue

            s_dt = self._parse_date(job.start_date, ref_date, flags)
            e_dt = self._parse_date(job.end_date, ref_date, flags)
            if e_dt < s_dt:
                flags.append(f"job_{j_id}:end_before_start")
                continue

            if latest_end_date is None or e_dt > latest_end_date:
                latest_end_date = e_dt

            sen_key = job.seniority_level.value if isinstance(job.seniority_level, SeniorityLevel) else str(job.seniority_level)
            sen_mult = getattr(self.config.seniority_weights, sen_key, 1.0)

            has_rich = any(analysis_map.get(s) == RichnessLabel.RICH_CONTEXT for s in spans)
            has_ambiguous = any(analysis_map.get(s) == RichnessLabel.AMBIGUOUS for s in spans)
            if has_rich:
                density_mult = self.config.context_weights.rich_context
            elif has_ambiguous:
                density_mult = self.config.context_weights.ambiguous
            else:
                density_mult = self.config.context_weights.list_only

            combined_weight = sen_mult * density_mult
            cur_y, cur_m = s_dt.year, s_dt.month
            end_y, end_m = e_dt.year, e_dt.month

            while (cur_y < end_y) or (cur_y == end_y and cur_m <= end_m):
                m_key = (cur_y, cur_m)
                month_weight_map[m_key] = max(month_weight_map.get(m_key, 0.0), combined_weight)
                cur_m += 1
                if cur_m > 12:
                    cur_m = 1
                    cur_y += 1

        return sum(month_weight_map.values()), latest_end_date

    def _map_experience_to_proficiency(self, effective_months: float) -> float:
        milestones = sorted(self.config.normalization.milestones_months.items())
        for i in range(len(milestones) - 1):
            m1, s1 = milestones[i]
            m2, s2 = milestones[i + 1]
            if m1 <= effective_months <= m2:
                return s1 + (effective_months - m1) * (s2 - s1) / (m2 - m1)
        return milestones[-1][1]

    def estimate(
        self,
        skill: ExtractedCVSkill,
        mappings: List[SpanMapping],
        job_blocks: List[JobBlock],
        *,
        span_cache: Optional[Dict[str, SpanRichness]] = None,
        degraded_spans: Optional[set[str]] = None,
    ) -> ProficiencyResult:
        jobs_dict = {jb.job_id: jb for jb in job_blocks}
        flags: List[str] = []
        ref_date = self._get_reference_date()

        skill_mappings = [m for m in mappings if m.span in skill.evidence_spans]
        span_analyses, had_fallback = self._analyze_span_richness(
            skill, skill_mappings, span_cache=span_cache, degraded_spans=degraded_spans
        )
        if had_fallback:
            flags.append("richness_analysis_fallback")

        effective_months, latest_end_date = self._calculate_effective_months(
            skill_mappings=skill_mappings,
            jobs_dict=jobs_dict,
            span_analyses=span_analyses,
            ref_date=ref_date,
            flags=flags,
        )

        raw_proficiency = self._map_experience_to_proficiency(effective_months)
        final_proficiency = min(5.0, max(1.0, raw_proficiency))

        recency_flag = False
        if latest_end_date:
            delta_years = max(0.0, (ref_date - latest_end_date).days / 365.25)
            if delta_years > self.config.recency_years_threshold:
                recency_flag = True

        total_spans = len(span_analyses)
        rich_spans = sum(1 for a in span_analyses if a.richness_label == RichnessLabel.RICH_CONTEXT)
        c_evidence = (rich_spans / total_spans) if total_spans > 0 else 0.0

        return ProficiencyResult(
            skill_id=skill.skill_id,
            proficiency=final_proficiency,
            c_evidence=c_evidence,
            effective_months=effective_months,
            recency_flag=recency_flag,
            degraded=len(flags) > 0,
            flags=flags,
        )
