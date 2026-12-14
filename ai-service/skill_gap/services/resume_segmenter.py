import re
from typing import List, Optional, Tuple

from pydantic import BaseModel

from app.provider_routing import ProviderUnavailable
from matching_cv.app.services.section_tagger import find_section_spans
from skill_gap.adapters.config import AppConfig
from skill_gap.adapters.llm_client import LLMClient
from skill_gap.domain.models import (
    ExtractedCVSkill,
    JobBlock,
    SegmenterOutput,
    SpanMapping,
    UNASSIGNED_JOB_ID,
)

PRESENT_TOKENS = {
    "present", "current", "now", "nay", "hien tai", "hiện tại",
    "till date", "to date", "den nay", "đến nay", "null", "none",
}


class JobBlockExtraction(BaseModel):
    job_blocks: List[JobBlock]


class SpanMappingExtraction(BaseModel):
    span_mappings: List[SpanMapping]


def project_source_blocks(cv: str):
    """Yield project headings and their verbatim bodies from the original CV."""
    for section in find_section_spans(cv):
        if section.name != "projects":
            continue
        body = cv[section.start:section.end]
        headings = list(re.finditer(r"(?m)^([^\s•*\-][^\r\n|]{1,90}?)[ \t]+[–—|\-][ \t]+[^\n]+", body))
        for index, heading in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
            yield heading.group(1).strip(), body[heading.start():end]


def named_project_passages(cv: str) -> dict[str, str]:
    """Keep source-grounded project context separate from employment duration."""
    return {name: " ".join(block.casefold().split()) for name, block in project_source_blocks(cv)}


class ResumeSegmenter:
    """Segments a CV into JobBlocks and maps evidence spans using temporal/year grounding + substring fast-path."""

    def __init__(self, llm_client: LLMClient, config: Optional[AppConfig] = None):
        self.llm_client = llm_client
        self.config = config or AppConfig()

    @staticmethod
    def _normalize_iso_month(date_val: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
        if not date_val or not str(date_val).strip():
            return None, None
        s = str(date_val).strip().lower()
        if s in PRESENT_TOKENS:
            return None, None
        m = re.match(r"^(\d{4})-(0?[1-9]|1[0-2])$", s)
        if m:
            return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}", None
        m_yr = re.match(r"^(\d{4})$", s)
        if m_yr:
            return f"{int(m_yr.group(1)):04d}-01", None
        return None, f"invalid_iso_date:{date_val}"

    def _validate_temporal_and_year_grounding(
        self,
        jb: JobBlock,
        cv_text: str,
        ref_date_iso: str,
    ) -> List[str]:
        block_flags: List[str] = []
        ref_ym = ref_date_iso[:7] if ref_date_iso and len(ref_date_iso) >= 7 else "2024-06"

        iso_s, err_s = self._normalize_iso_month(jb.start_date)
        iso_e, err_e = self._normalize_iso_month(jb.end_date)
        if err_s:
            block_flags.append(err_s)
        if err_e:
            block_flags.append(err_e)
        jb.start_date = iso_s
        jb.end_date = iso_e

        if iso_s and iso_s > ref_ym:
            block_flags.append(f"start_after_ref_date:{iso_s}>{ref_ym}")
        if iso_e and iso_e > ref_ym:
            block_flags.append(f"end_after_ref_date:{iso_e}>{ref_ym}")
        if iso_s and iso_e and iso_s > iso_e:
            block_flags.append(f"start_after_end:{iso_s}>{iso_e}")

        cv_years = set(re.findall(r"\b(19\d{2}|20\d{2})\b", cv_text or ""))
        if cv_years:
            if iso_s and iso_s[:4] not in cv_years:
                block_flags.append(f"hallucinated_year:{iso_s[:4]}_not_in_cv")
            if iso_e and iso_e[:4] not in cv_years:
                block_flags.append(f"hallucinated_year:{iso_e[:4]}_not_in_cv")
        return block_flags

    def segment(self, cv_text: str, cv_skills: List[ExtractedCVSkill]) -> SegmenterOutput:
        flags: List[str] = []
        degraded = False
        ref_date = self.config.get_reference_date()

        try:
            if getattr(type(self.llm_client), "supports_typed_dspy", False) is True:
                extracted_jobs = self.llm_client.extract_job_blocks(cv_text)
            else:
                extracted_jobs = self.llm_client.complete(
                    f"Extract all work experience JobBlocks from the CV.\n\nCV Text:\n{cv_text}",
                    JobBlockExtraction,
                )
        except ProviderUnavailable:
            raise
        except Exception as e:
            return SegmenterOutput(
                job_blocks=[],
                span_mappings=[],
                degraded=True,
                flags=[f"llm_job_extraction_failed:{str(e)}"],
            )

        seen_job_ids = set()
        validated_blocks: List[JobBlock] = []
        for jb in extracted_jobs.job_blocks:
            if jb.job_id in seen_job_ids:
                flags.append(f"duplicate_job_id:{jb.job_id}")
                degraded = True
                jb.job_id = f"{jb.job_id}_{len(seen_job_ids) + 1}"
            seen_job_ids.add(jb.job_id)

            block_flags = self._validate_temporal_and_year_grounding(jb, cv_text, ref_date)
            if block_flags:
                flags.extend([f"job_{jb.job_id}:{bf}" for bf in block_flags])
                degraded = True
            validated_blocks.append(jb)

        spans_list: List[str] = []
        seen_spans = set()
        for skill in cv_skills:
            for span in skill.evidence_spans:
                if span not in seen_spans:
                    seen_spans.add(span)
                    spans_list.append(span)

        if not spans_list:
            return SegmenterOutput(job_blocks=validated_blocks, span_mappings=[], degraded=degraded, flags=flags)

        if not validated_blocks:
            return SegmenterOutput(
                job_blocks=[],
                span_mappings=[SpanMapping(span=span, job_id=UNASSIGNED_JOB_ID) for span in spans_list],
                degraded=degraded,
                flags=flags,
            )

        def _norm_ws(s: str) -> str:
            return " ".join(s.strip().lower().split())

        block_corpora = [
            (jb.job_id, _norm_ws(f"{jb.title or ''} {jb.raw_text or ''}"))
            for jb in validated_blocks
        ]
        deterministic_map: dict[str, SpanMapping] = {}
        unresolved_spans: List[str] = []
        for span in spans_list:
            s_norm = _norm_ws(span)
            if not s_norm:
                deterministic_map[span] = SpanMapping(span=span, job_id=UNASSIGNED_JOB_ID)
                continue
            matched_job_ids = [jid for jid, corpus in block_corpora if corpus and s_norm in corpus]
            if len(matched_job_ids) == 1:
                deterministic_map[span] = SpanMapping(span=span, job_id=matched_job_ids[0])
            else:
                unresolved_spans.append(span)

        if not unresolved_spans:
            return SegmenterOutput(
                job_blocks=validated_blocks,
                span_mappings=[deterministic_map[s] for s in spans_list],
                degraded=degraded,
                flags=flags,
            )

        jobs_context = "\n".join(
            f"[{jb.job_id}] {jb.title} ({jb.start_date} - {jb.end_date}):\n{jb.raw_text}"
            for jb in validated_blocks
        )
        spans_context = "\n".join(f"- {span}" for span in unresolved_spans)

        try:
            if getattr(type(self.llm_client), "supports_typed_dspy", False) is True:
                mapped_spans = self.llm_client.map_spans(jobs_context, spans_context)
            else:
                mapped_spans = self.llm_client.complete(
                    f"Job Blocks:\n{jobs_context}\n\nEvidence Spans to map:\n{spans_context}\n\n"
                    f'Assign "{UNASSIGNED_JOB_ID}" when a span is outside all job blocks.',
                    SpanMappingExtraction,
                )
            llm_map = {m.span: m for m in mapped_spans.span_mappings}
            mappings = [
                deterministic_map[s] if s in deterministic_map
                else llm_map.get(s, SpanMapping(span=s, job_id=UNASSIGNED_JOB_ID))
                for s in spans_list
            ]
        except ProviderUnavailable:
            raise
        except Exception as e:
            flags.append(f"llm_span_mapping_failed:{str(e)}")
            degraded = True
            mappings = [
                deterministic_map.get(span, SpanMapping(span=span, job_id=UNASSIGNED_JOB_ID))
                for span in spans_list
            ]

        return SegmenterOutput(
            job_blocks=validated_blocks,
            span_mappings=mappings,
            degraded=degraded,
            flags=flags,
        )
