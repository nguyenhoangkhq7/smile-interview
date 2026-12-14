"""Compare each source-backed duty against the candidate's original CV."""

import json
import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Literal

from pydantic import BaseModel, Field

from app.provider_routing import ProviderUnavailable
from matching_cv.app.services.section_tagger import CV_SECTION_ALIASES, find_section_spans, normalize_line
from skill_gap.domain.enums import SemanticAlignment
from skill_gap.domain.models import JD_DUTIES_SKILL_ID, JobTask, SkillGapResult, TaskCvFinding, TaskEvidenceReview

logger = logging.getLogger(__name__)
BATCH_SIZE = 8
_PARTIAL_EVIDENCE_TRANSFER = 0.5
_PASSAGE_SPLIT = re.compile(
    r"(?<=[.!?])\s+|\r?\n[ \t]*\r?\n|\r?\n(?=[ \t]*(?:[-*•●▪‣◦]|\d+[.)])\s+)"
)
_CONTACT_LINE = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+|"
    r"(?:\+?\d[\d\s().-]{6,}\d)|"
    r"\b(?:https?://|www\.|github|linkedin|gitlab|portfolio)\b",
    re.I,
)


class IndexedFinding(BaseModel):
    kind: Literal["DEMONSTRATED", "LIMITATION"]
    statement: str = Field(min_length=1)
    passage_id: int = Field(ge=1)


class TaskComparison(BaseModel):
    task_id: str
    evidence: list[IndexedFinding] = Field(default_factory=list)
    needs_verification: list[str] = Field(default_factory=list)
    cv_suggestion: str | None = None


class TaskComparisons(BaseModel):
    tasks: list[TaskComparison]


def _cv_suggestion(text: str | None, gaps: list[str]) -> str | None:
    """Discard unusable editing advice without losing an otherwise valid comparison."""
    suggestion = " ".join((text or "").split())
    if not gaps or not suggestion or len(suggestion) > 400 or _CONTACT_LINE.search(suggestion):
        return None
    if any(suggestion.casefold() == gap.casefold() for gap in gaps):
        return None
    return suggestion


def _verified_review(comparison: TaskComparison, passages: dict[int, str]) -> TaskEvidenceReview:
    evidence = []
    for item in comparison.evidence:
        quote = passages.get(item.passage_id)
        if not quote or not item.statement.strip():
            raise ValueError("Task evidence must quote the original CV")
        evidence.append(TaskCvFinding(kind=item.kind, cv_quote=quote, statement=item.statement.strip()))
    gaps = list(dict.fromkeys(gap.strip() for gap in comparison.needs_verification if gap.strip()))
    supports = any(item.kind == "DEMONSTRATED" for item in evidence)
    if not gaps and (not supports or any(item.kind == "LIMITATION" for item in evidence)):
        raise ValueError("Incomplete evidence requires a verification point")
    return TaskEvidenceReview(
        status=("PARTIAL" if gaps else "SUPPORTED") if supports else "NEEDS_VERIFICATION",
        evidence=evidence,
        needs_verification=gaps,
        cv_suggestion=_cv_suggestion(comparison.cv_suggestion, gaps),
    )


def _compare_batch(client, passages: dict[int, str], tasks: list[JobTask]) -> None:
    pending = {task.task_id: task for task in tasks}
    for _ in range(2):
        if not pending:
            return
        payload = json.dumps(
            {
                "cv_passages": passages,
                "tasks": [
                    {"task_id": task.task_id, "jd_passage": task.evidence_text, "outcomes": task.source_outcomes}
                    for task in pending.values()
                ],
            },
            ensure_ascii=False,
        )
        try:
            if getattr(type(client), "supports_typed_dspy", False) is True:
                result = client.compare_task_evidence(payload)
            else:
                result = client.complete(
                    "Compare each JD duty against the numbered CV passages and return TaskComparisons.\nData:\n"
                    + payload,
                    TaskComparisons,
                )
        except ProviderUnavailable:
            raise
        except Exception as error:
            logger.warning("Task evidence comparison failed (%s)", type(error).__name__)
            continue
        counts = Counter(item.task_id for item in result.tasks)
        for item in result.tasks:
            if item.task_id not in pending or counts[item.task_id] != 1:
                continue
            try:
                pending[item.task_id].cv_review = _verified_review(item, passages)
            except ValueError:
                continue
            del pending[item.task_id]
    for task in pending.values():
        task.cv_review = TaskEvidenceReview(status="UNAVAILABLE")


def _is_header_noise(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if _CONTACT_LINE.search(stripped):
        return True
    if normalize_line(stripped) in CV_SECTION_ALIASES:
        return True
    return not re.search(r"[.!?]$", stripped) and len(stripped.split()) < 8


def split_cv_passages(cv: str) -> dict[int, str]:
    """Split CV text into clean verbatim passages without merging header/contact blocks."""
    sections = find_section_spans(cv, "CV")
    has_named_sections = any(s.name not in {"header", "unknown"} for s in sections)
    chunks: list[str] = []
    for section in sections:
        body = cv[section.start:section.end]
        if section.heading_text and section.name != "unknown":
            _, sep, rest = body.partition("\n")
            body = rest if sep else ""
        if section.name == "header" and has_named_sections:
            kept = [line for line in body.splitlines() if not _is_header_noise(line)]
            body = "\n".join(kept)
        if not body.strip():
            continue
        for part in _PASSAGE_SPLIT.split(body):
            cleaned = part.strip()
            if not cleaned or normalize_line(cleaned) in CV_SECTION_ALIASES:
                continue
            chunks.append(cleaned)
    return dict(enumerate(chunks, 1))


def reconcile_task_evidence_alignment(results: list[SkillGapResult]) -> None:
    """Merge demonstrated task quotes into cv_evidence_spans and reconcile MISSING alignment & gap metrics."""
    for result in results:
        if result.jd_skill_id == JD_DUTIES_SKILL_ID:
            continue
        demonstrated_quotes = list(dict.fromkeys(
            item.cv_quote.strip()
            for task in result.job_tasks
            if task.cv_review and task.cv_review.status in {"SUPPORTED", "PARTIAL"}
            for item in task.cv_review.evidence
            if item.kind == "DEMONSTRATED" and item.cv_quote.strip()
        ))
        if not demonstrated_quotes:
            continue
        seen = {" ".join(span.split()).casefold() for span in result.cv_evidence_spans if span.strip()}
        for quote in demonstrated_quotes:
            key = " ".join(quote.split()).casefold()
            if key not in seen:
                result.cv_evidence_spans.append(quote)
                seen.add(key)
        if result.semantic_alignment == SemanticAlignment.MISSING:
            result.semantic_alignment = SemanticAlignment.PARTIAL
            result.is_substituted = True
            shortfall = max(0.0, result.required_proficiency - _PARTIAL_EVIDENCE_TRANSFER * result.candidate_proficiency)
            result.gap_magnitude = min(1.0, max(0.0, shortfall / 4.0))
            depth_factor = min(1.0, max(0.0, result.required_proficiency / 5.0))
            result.priority = result.importance_weight * depth_factor * result.gap_magnitude


def compare_task_evidence(client, cv: str, results: list[SkillGapResult]) -> bool:
    tasks = [task for result in results for task in result.job_tasks if task.source_outcomes]
    if tasks:
        passages = split_cv_passages(cv)
        with ThreadPoolExecutor(max_workers=2) as executor:
            batches = [
                executor.submit(copy_context().run, _compare_batch, client, passages, tasks[start:start + BATCH_SIZE])
                for start in range(0, len(tasks), BATCH_SIZE)
            ]
            for batch in batches:
                batch.result()
        reconcile_task_evidence_alignment(results)
    return any(task.cv_review and task.cv_review.status == "UNAVAILABLE" for task in tasks)
