"""Typed task boundary with the original prompts for legacy completion clients."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Callable, Protocol, TypeVar, cast

from pydantic import BaseModel

from skill_gap.domain.models import UNASSIGNED_JOB_ID

if TYPE_CHECKING:
    from skill_gap.services.jd_source_coverage import JDSourceAudit
    from skill_gap.services.proficiency_estimator import SpanAnalysisList
    from skill_gap.services.resume_segmenter import JobBlockExtraction, SpanMappingExtraction
    from skill_gap.services.task_evidence import TaskComparisons

T = TypeVar("T", bound=BaseModel)


class CompletionClient(Protocol):
    def complete(self, prompt: str, schema: type[T]) -> T: ...


class SkillGapTaskClient(Protocol):
    def extract_job_blocks(self, cv_text: str) -> JobBlockExtraction: ...
    def map_spans(self, jobs_context: str, spans_context: str) -> SpanMappingExtraction: ...
    def audit_jd_sources(self, context: str) -> JDSourceAudit: ...
    def analyze_span_richness(self, skill_id: str, spans_json: str) -> SpanAnalysisList: ...
    def compare_task_evidence(self, context: str) -> TaskComparisons: ...


class LegacyTaskClient:
    def __init__(self, client: CompletionClient) -> None:
        self.client = client

    def extract_job_blocks(self, cv_text: str) -> JobBlockExtraction:
        from skill_gap.services.resume_segmenter import JobBlockExtraction

        return self.client.complete(
            f"Extract all work experience JobBlocks from the CV.\n\nCV Text:\n{cv_text}",
            JobBlockExtraction,
        )

    def map_spans(self, jobs_context: str, spans_context: str) -> SpanMappingExtraction:
        from skill_gap.services.resume_segmenter import SpanMappingExtraction

        return self.client.complete(
            f"Job Blocks:\n{jobs_context}\n\nEvidence Spans to map:\n{spans_context}\n\n"
            f'Assign "{UNASSIGNED_JOB_ID}" when a span is outside all job blocks.',
            SpanMappingExtraction,
        )

    def audit_jd_sources(self, context: str) -> JDSourceAudit:
        from skill_gap.services.jd_source_coverage import JDSourceAudit, _audit_prompt

        return self.client.complete(_audit_prompt(context), JDSourceAudit)

    def analyze_span_richness(self, skill_id: str, spans_json: str) -> SpanAnalysisList:
        from skill_gap.services.proficiency_estimator import SpanAnalysisList

        return self.client.complete(
            f'Analyze CV evidence for skill "{skill_id}". Label concrete project work RICH_CONTEXT, '
            "bare keywords or generic claims LIST_ONLY, and unclear or peripheral work AMBIGUOUS. "
            "Return one analysis per input ID and set the span field to that ID.\n\n"
            f"Spans:\n{spans_json}",
            SpanAnalysisList,
        )

    def compare_task_evidence(self, context: str) -> TaskComparisons:
        from skill_gap.services.task_evidence import TaskComparisons

        return self.client.complete(
            "Compare each JD duty against the numbered CV passages and return TaskComparisons.\nData:\n" + context,
            TaskComparisons,
        )


def task_client(client: CompletionClient) -> SkillGapTaskClient:
    if getattr(type(client), "supports_typed_dspy", False) is True:
        return cast(SkillGapTaskClient, client)
    return LegacyTaskClient(client)


def legacy_prompt_operation(
    client: SkillGapTaskClient, prompt: str, schema_name: str,
) -> Callable[[], BaseModel] | None:
    if schema_name == "JobBlockExtraction":
        cv_text = prompt.split("CV Text:", 1)[-1].strip() if "CV Text:" in prompt else prompt
        return lambda: client.extract_job_blocks(cv_text)
    if schema_name == "SpanMappingExtraction":
        jobs_ctx, spans_ctx = prompt, prompt
        if "Job Blocks:" in prompt and "Evidence Spans to map:" in prompt:
            part1 = prompt.split("Job Blocks:", 1)[1]
            jobs_ctx, rest = part1.split("Evidence Spans to map:", 1)
            spans_ctx = rest.split("Assign ", 1)[0]
        return lambda: client.map_spans(jobs_ctx.strip(), spans_ctx.strip())
    if schema_name == "JDSourceAudit":
        data = prompt.split("Data:", 1)[-1].strip() if "Data:" in prompt else prompt
        return lambda: client.audit_jd_sources(data)
    if schema_name == "SpanAnalysisList":
        match = re.search(r'skill\s+"([^"]+)"', prompt)
        skill_id = match.group(1) if match else "unknown_skill"
        spans_txt = prompt.split("Spans:", 1)[-1].strip() if "Spans:" in prompt else prompt
        return lambda: client.analyze_span_richness(skill_id, spans_txt)
    if schema_name == "TaskComparisons":
        data = prompt.split("Data:", 1)[-1].strip() if "Data:" in prompt else prompt
        return lambda: client.compare_task_evidence(data)
    return None
