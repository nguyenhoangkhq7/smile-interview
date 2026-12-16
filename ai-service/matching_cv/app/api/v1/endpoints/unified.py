"""Unified matching_cv endpoints and the matching_cv → skill_gap pipeline."""

import asyncio
import json
import logging
import uuid
from time import monotonic
from collections.abc import AsyncIterator, Callable
from threading import get_ident
from typing import Annotated, Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.ai_runtime import ERROR_CODE_HEADER, active
from app.analysis_progress import ExtractionSnapshot, Phase, Step, listen_for_steps
from app.stage_checkpoint import StageCheckpointStore, scope_analysis_refresh
from matching_cv.app.container import MatchedDocuments, match_documents
from matching_cv.app.core.config import settings
from matching_cv.app.eligibility.work_history import analysis_month
from matching_cv.app.schemas.module1 import Module1Output
from matching_cv.app.schemas.unified_skill_extraction import UnifiedExtractFileResponse
from matching_cv.app.services.document_parser import document_parser_service
from matching_cv.app.services.standardized_output_builder import Module1OutputError
from matching_cv.app.services.unified_skill_service import unified_skill_service
from skill_gap.api.routes import _get_orchestrator
from skill_gap.api.schemas import AnalyzeWithReportResponse
from skill_gap.domain.enums import SemanticAlignment
from skill_gap.domain.models import (
    MAX_PARTIAL_TRANSFER, MatchResult, MatchingScoreEvidence, ScoreFactors, SkillGapResult,
)

logger = logging.getLogger(__name__)
stage_logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/v1", tags=["Matching CV"])
PROGRESS_MEDIA_TYPE = "application/x-ndjson"
MATCHING_ERROR_CODE = "AI_MATCHING_FAILED"
_matching_checkpoints = StageCheckpointStore()


def clear_matching_checkpoints() -> None:
    _matching_checkpoints.clear()


async def read_inputs(request: Request) -> tuple[str, str, Optional[str]]:
    content_type = request.headers.get("content-type", "").lower()
    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()

        async def get_text(name: str) -> str:
            uploaded = form.get(f"{name}_file")
            if uploaded is not None and hasattr(uploaded, "read") and getattr(uploaded, "filename", None):
                return (await document_parser_service.parse_file(uploaded)).raw_text
            return str(form.get(f"{name}_text") or "").strip()

        analysis_id = form.get("analysis_id")
        return await get_text("cv"), await get_text("jd"), str(analysis_id) if analysis_id else None

    try:
        payload = await request.json()
    except Exception as error:
        raise HTTPException(status_code=400, detail="Invalid request body format.") from error
    return str(payload.get("cv_text") or "").strip(), str(payload.get("jd_text") or "").strip(), payload.get("analysis_id")


async def run_matching(cv_text: str, jd_text: str, *, include_compatibility_score: bool = False):
    revision = active.get().revision
    month = analysis_month()
    cached = _matching_checkpoints.get(
        "matching_cv", revision, month, include_compatibility_score, cv_text, jd_text
    )
    if cached is not None:
        logger.info("matching_cv.checkpoint_hit revision=%d", revision)
        return cached
    try:
        result = await match_documents(cv_text, jd_text, include_compatibility_score=include_compatibility_score)
        _matching_checkpoints.put(
            "matching_cv", result, revision, month, include_compatibility_score, cv_text, jd_text
        )
        return result
    except Module1OutputError as error:
        logger.warning("matching_cv analysis failed error_code=%s: %s", MATCHING_ERROR_CODE, error)
        raise HTTPException(
            status_code=503,
            detail="Không thể hoàn tất phân tích kỹ năng từ CV và JD.",
            headers={ERROR_CODE_HEADER: MATCHING_ERROR_CODE},
        ) from error


@router.post("/match", response_model=Module1Output, status_code=status.HTTP_200_OK)
async def match(request: Request) -> Module1Output:
    cv_text, jd_text, _ = await read_inputs(request)
    if not cv_text or not jd_text:
        raise HTTPException(status_code=400, detail="Both CV content and JD content (file or text) are required.")
    return (await run_matching(cv_text, jd_text, include_compatibility_score=True)).output


def _uses_gnn_product_score() -> bool:
    return settings.PRODUCT_MATCHING_SCORE_MODE == "gnn"


def compute_product_matching_score(
    skills: list[SkillGapResult],
    match_results: list[MatchResult],
) -> float:
    """Compute transparent weighted CV-JD readiness score in [0.0, 1.0] from Module 1+2 outputs."""
    breakdown = scoring_breakdown(skills, match_results, "WEIGHTED_COVERAGE")
    return _readiness_score(breakdown)


def _readiness_score(breakdown: MatchingScoreEvidence) -> float:
    return round(breakdown.weighted_coverage / breakdown.weight_total, 4) if breakdown.weight_total else 0.0


def scoring_breakdown(
    skills: list[SkillGapResult], match_results: list[MatchResult], method: str
) -> MatchingScoreEvidence:

    matches_by_jd = {m.jd_skill_id: m for m in match_results}
    total_weight = sum(max(0.0, float(s.importance_weight)) for s in skills)
    use_uniform = total_weight <= 1e-12

    weighted_sum = 0.0
    denom = 0.0
    factors: dict[str, ScoreFactors] = {}
    for skill in skills:
        weight = 1.0 if use_uniform else max(0.0, float(skill.importance_weight))

        match = matches_by_jd.get(skill.jd_skill_id)
        if match is None or skill.semantic_alignment == SemanticAlignment.MISSING:
            transfer = 0.0
        elif match.has_verified_equivalence:
            transfer = 1.0
        else:
            transfer = min(MAX_PARTIAL_TRANSFER, match.soft_match)

        req_level = max(1.0, float(skill.required_proficiency))
        cand_level = max(0.0, float(getattr(skill, "candidate_proficiency", 1.0)))
        depth_ratio = min(1.0, cand_level / req_level)
        coverage = transfer * depth_ratio

        weighted_sum += weight * coverage
        denom += weight
        factors[skill.jd_skill_id] = ScoreFactors(
            estimated=cand_level, similarity=match.soft_match if match is not None else None,
            transfer=transfer, gap=skill.gap_magnitude, coverage=coverage,
        )

    return MatchingScoreEvidence(method=method, weight_total=denom, weighted_coverage=weighted_sum, skills=factors)


@router.post("/pipeline/analyze", response_model=AnalyzeWithReportResponse, status_code=status.HTTP_200_OK)
async def analyze(
    request: Request,
    refresh_job_id: Annotated[uuid.UUID | None, Header(alias="X-Analysis-Refresh-Job")] = None,
) -> AnalyzeWithReportResponse | StreamingResponse:
    cv_text, jd_text, analysis_id = await read_inputs(request)
    if not cv_text or not jd_text:
        raise HTTPException(status_code=400, detail="Both CV content and JD content (file or text) are required.")
    resolved_id = analysis_id or str(uuid.uuid4())
    if request.headers.get("accept") == PROGRESS_MEDIA_TYPE:
        return StreamingResponse(
            stream_analysis(request, (cv_text, jd_text), resolved_id, refresh_job_id),
            media_type=PROGRESS_MEDIA_TYPE,
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    with scope_analysis_refresh(refresh_job_id):
        documents = await run_matching(
            cv_text,
            jd_text,
            include_compatibility_score=_uses_gnn_product_score(),
        )
        return await analyze_gaps(request, documents, resolved_id)


async def stream_analysis(
    request: Request, texts: tuple[str, str], analysis_id: str, refresh_job_id: uuid.UUID | None = None,
) -> AsyncIterator[str]:
    events: asyncio.Queue[tuple[str | None, asyncio.Future[None] | None]] = asyncio.Queue()
    loop = asyncio.get_running_loop()
    loop_thread = get_ident()

    def send(event: str | None, delivered: asyncio.Future[None] | None = None) -> None:
        # Stages can be reported from the event loop or a LangGraph worker thread.
        loop.call_soon_threadsafe(events.put_nowait, (event, delivered))

    def send_step(phase: Phase, step: Step, extraction: ExtractionSnapshot | None) -> asyncio.Future[None] | None:
        delivered = loop.create_future() if get_ident() == loop_thread else None
        event: dict[str, object] = {"phase": phase, "step": step}
        if extraction is not None:
            event["extraction"] = extraction
        send(json.dumps(event, ensure_ascii=False), delivered)
        return delivered

    async def produce() -> None:
        with scope_analysis_refresh(refresh_job_id), listen_for_steps(send_step):
            await run_streamed_analysis(request, texts, analysis_id, send)

    producer = asyncio.create_task(produce())
    try:
        while True:
            event, delivered = await events.get()
            if event is None:
                break
            yield event + "\n"
            # Publish the marker before starting work that blocks the event loop.
            if delivered is not None and not delivered.done():
                delivered.set_result(None)
    finally:
        producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)


async def run_streamed_analysis(
    request: Request,
    texts: tuple[str, str],
    analysis_id: str,
    send: Callable[[str | None], None],
) -> None:
    try:
        started = monotonic()
        send(json.dumps({"phase": Phase.MATCHING}))
        documents = await run_matching(
            *texts,
            include_compatibility_score=_uses_gnn_product_score(),
        )
        matched = monotonic()
        stage_logger.info("analysis.stage.completed stage=matching elapsed_seconds=%.3f", matched - started)
        send(json.dumps({"phase": Phase.SKILL_GAPS}))
        result = await analyze_gaps(request, documents, analysis_id)
        stage_logger.info("analysis.stage.completed stage=skill_gaps elapsed_seconds=%.3f", monotonic() - matched)
        send(result.model_dump_json())
    except Exception as exc:
        error_code = (
            getattr(exc, "code", None)
            or getattr(exc, "error_code", None)
            or (getattr(exc, "headers", None) or {}).get(ERROR_CODE_HEADER)
            or "AI_PIPELINE_FAILED"
        )
        logger.exception("Streaming analysis failed error_code=%s", error_code)
        send(json.dumps({"error": "ANALYSIS_FAILED", "error_code": error_code}))
    finally:
        send(None)


async def analyze_gaps(request: Request, documents: MatchedDocuments, analysis_id: str) -> AnalyzeWithReportResponse:
    match_result = documents.output
    skills, report = await run_in_threadpool(
        _get_orchestrator(request).run_pipeline_with_report,
        cv_text=documents.cv_text,
        jd_text=documents.jd_text,
        cv_skills=match_result.cv_skills,
        jd_skills=match_result.jd_skills,
        match_results=match_result.match_results,
        analysis_id=analysis_id,
    )
    uses_gnn = _uses_gnn_product_score()
    report.scoring = scoring_breakdown(skills, match_result.match_results, "GNN" if uses_gnn else "WEIGHTED_COVERAGE")
    report.matching_score = documents.matching_score if uses_gnn else _readiness_score(report.scoring)
    report.eligibility = match_result.eligibility
    return AnalyzeWithReportResponse(analysis_id=analysis_id, skills=skills, report=report)


class PracticeJDInput(BaseModel):
    jd_text: str = Field(min_length=20, max_length=30_000)


class PracticeJDSkill(BaseModel):
    code: str
    name: str
    evidence: str


class PracticeJDResult(BaseModel):
    text: str
    skills: list[PracticeJDSkill]


@router.post("/practice/jd-skills", tags=["Study Practice"])
async def extract_practice_jd_skills(payload: PracticeJDInput) -> PracticeJDResult:
    extraction = await unified_skill_service.extract_unified_from_texts(jd_text=payload.jd_text)
    jd = extraction.jd
    if not jd or not jd.explicit or not jd.raw_text:
        raise HTTPException(status_code=503, detail="Không thể phân tích JD lúc này. Vui lòng thử lại.")

    skills = []
    for skill in jd.explicit.skills:
        if skill.kind in {"context", "certification"} or len(skill.skill_id) > 128 or len(skill.label) > 255:
            continue
        evidence = next((item.sentence for item in skill.evidences
                         if item.verbatim_ok and item.offset_resolved and item.sentence.strip()
                         and item.sentence in jd.raw_text), None)
        if evidence:
            skills.append(PracticeJDSkill(code=skill.skill_id, name=skill.label, evidence=evidence))
    return PracticeJDResult(text=jd.raw_text, skills=skills)


@router.post(
    "/extract-all-from-file",
    response_model=UnifiedExtractFileResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract explicit and implicit skills from CV and/or JD files",
)
async def extract_all_from_file(
    cv_file: Optional[UploadFile] = File(
        default=None,
        description="Candidate CV document file (.pdf or .txt)",
    ),
    jd_file: Optional[UploadFile] = File(
        default=None,
        description="Job Description document file (.pdf or .txt)",
    ),
    file: Optional[UploadFile] = File(
        default=None,
        description="Single document file (.pdf or .txt) when testing one file with document_type",
    ),
    document_type: Optional[str] = Form(
        default="CV",
        description="Document type ('CV' or 'JD') when uploading via the single 'file' field",
    ),
) -> UnifiedExtractFileResponse:
    return await unified_skill_service.extract_unified_from_files(
        cv_file=cv_file,
        jd_file=jd_file,
        file=file,
        document_type=document_type,
    )
