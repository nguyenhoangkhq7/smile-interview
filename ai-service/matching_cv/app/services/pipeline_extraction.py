"""Cached and live extraction stage for the analyze pipeline."""
from dataclasses import dataclass
import hashlib
import logging
import time
from typing import Optional, Protocol, Tuple

from fastapi import UploadFile

from app.analysis_progress import ExtractedSkillSnapshot
from matching_cv.app.schemas.unified_skill_extraction import DocumentUnifiedResult, UnifiedExtractFileResponse
from matching_cv.app.services.skill_postprocessor import skill_postprocessor

logger = logging.getLogger(__name__)


def extracted_skill_snapshots(document: DocumentUnifiedResult | None) -> list[ExtractedSkillSnapshot] | None:
    if document is None or document.explicit is None:
        return None

    snapshots: list[ExtractedSkillSnapshot] = [
        {
            "skill_id": skill.skill_id,
            "skill_name": next(iter(skill.surface_forms), skill.skill_id),
            "type": skill.type,
            "confidence": skill.confidence,
            "evidence_spans": list(dict.fromkeys(item.sentence for item in skill.evidences if item.sentence.strip())),
        }
        for skill in document.explicit.skills
    ]
    snapshots.extend(
        {
            "skill_id": skill.skill_id,
            "skill_name": skill.label,
            "type": skill.type,
            "confidence": skill.confidence,
            "evidence_spans": list(dict.fromkeys(
                item.inferred_from for item in skill.evidences if item.inferred_from.strip()
            )),
        }
        for skill in document.validation.accepted_implicit_skills
    )
    return snapshots


class ExtractionCache(Protocol):
    """Cache interface needed by the extraction stage."""

    def parse_document(self, file_bytes: bytes, filename: str) -> str: ...

    def resolve_cached_extraction(
        self,
        cv_text: str,
        jd_text: str,
        cv_filename: str,
        jd_filename: str,
    ) -> Tuple[Optional[UnifiedExtractFileResponse], Optional[str], Optional[str]]: ...


class SkillExtractor(Protocol):
    """Live extraction interface used when no cached result matches."""

    async def extract_unified_from_files(
        self,
        cv_file: Optional[UploadFile],
        jd_file: Optional[UploadFile],
    ) -> UnifiedExtractFileResponse: ...


@dataclass(frozen=True)
class PipelineExtractionOutcome:
    unified_response: UnifiedExtractFileResponse
    matched_pair_id: Optional[str]
    cv_text: Optional[str]
    jd_text: Optional[str]
    duration_ms: float


class PipelineExtractionError(RuntimeError):
    """Live extraction failed after cache resolution was unavailable."""

    def __init__(self, cause: Exception, duration_ms: float) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.duration_ms = duration_ms


def refine_cached_pair(
    response: UnifiedExtractFileResponse, cv_text: str, jd_text: str
) -> Optional[UnifiedExtractFileResponse]:
    """Revalidate stored extractions against their exact source before embedding them."""
    from matching_cv.app.services.unified_skill_service import deduplicate_explicit_implicit

    updated = response.model_copy(deep=True)
    skills: set[str] = set()
    duplicates = 0
    for side, document, text in (("cv", updated.cv, cv_text), ("jd", updated.jd, jd_text)):
        if document is None or document.explicit is None:
            return None
        expected_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if document.text_sha256:
            if document.text_sha256 != expected_hash:
                return None
        elif document.raw_text != text:
            return None

        document.raw_text = text
        document.explicit = skill_postprocessor.refine_cached_extraction(
            document.explicit, text, document.document_type
        )
        document.validation = deduplicate_explicit_implicit(
            document.explicit, document.implicit, document.document_type
        )
        document.validation.validation_origin = "revalidated"
        skills.update(skill.skill_id for skill in document.explicit.skills)
        skills.update(skill.skill_id for skill in document.validation.accepted_implicit_skills)
        duplicates += len(document.validation.duplicate_implicit_skills)
        setattr(updated.summary, f"{side}_explicit_count", len(document.explicit.skills))
        setattr(updated.summary, f"{side}_implicit_count", len(document.validation.accepted_implicit_skills))

    updated.cv_text = cv_text
    updated.jd_text = jd_text
    updated.summary.total_unique_skills = len(skills)
    updated.summary.duplicate_count = duplicates
    return updated


class PipelineExtractionService:
    """Resolve cached extraction or run live extraction, preserving parsed text."""

    def __init__(self, cache: ExtractionCache, extractor: SkillExtractor) -> None:
        self._cache = cache
        self._extractor = extractor

    async def extract(
        self,
        *,
        cv_file: Optional[UploadFile],
        jd_file: Optional[UploadFile],
        run_id: str,
        cv_text: Optional[str] = None,
        jd_text: Optional[str] = None,
        cv_filename: str = "candidate.txt",
        jd_filename: str = "job-description.txt",
    ) -> PipelineExtractionOutcome:
        started_at = time.perf_counter()
        unified_response: Optional[UnifiedExtractFileResponse] = None
        matched_pair_id: Optional[str] = None
        resolved_cv_text: Optional[str] = None
        resolved_jd_text: Optional[str] = None

        if cv_file is not None and jd_file is not None:
            try:
                cv_bytes = await cv_file.read()
                jd_bytes = await jd_file.read()
                await cv_file.seek(0)
                await jd_file.seek(0)
                resolved_cv_text = self._cache.parse_document(cv_bytes, cv_file.filename or "")
                resolved_jd_text = self._cache.parse_document(jd_bytes, jd_file.filename or "")
                cached_response, matched_pair_id, _ = self._cache.resolve_cached_extraction(
                    cv_text=resolved_cv_text,
                    jd_text=resolved_jd_text,
                    cv_filename=cv_file.filename or "",
                    jd_filename=jd_file.filename or "",
                )
                if cached_response is not None:
                    unified_response = refine_cached_pair(cached_response, resolved_cv_text, resolved_jd_text)
                if unified_response is not None:
                    logger.info(
                        f"[{run_id}] Resolved offline cached extraction for pair: "
                        f"{matched_pair_id or 'corpus_match'}"
                    )
            except Exception as cache_error:
                logger.debug(f"[{run_id}] Cache lookup bypassed: {cache_error}")
                try:
                    await cv_file.seek(0)
                    await jd_file.seek(0)
                except Exception:
                    pass
        elif cv_text is not None and jd_text is not None:
            from matching_cv.app.services.document_parser import document_parser_service

            resolved_cv_text = document_parser_service.clean_extracted_text(cv_text)
            resolved_jd_text = document_parser_service.clean_extracted_text(jd_text)
            try:
                cached_response, matched_pair_id, _ = self._cache.resolve_cached_extraction(
                    cv_text=resolved_cv_text,
                    jd_text=resolved_jd_text,
                    cv_filename=cv_filename,
                    jd_filename=jd_filename,
                )
                if cached_response is not None:
                    unified_response = refine_cached_pair(cached_response, resolved_cv_text, resolved_jd_text)
                if unified_response is not None:
                    logger.info(
                        f"[{run_id}] Resolved offline cached extraction for pair: "
                        f"{matched_pair_id or 'corpus_match'}"
                    )
            except Exception as cache_error:
                logger.debug(f"[{run_id}] Cache lookup bypassed: {cache_error}")

        if unified_response is None:
            matched_pair_id = None
            try:
                if cv_file is None and jd_file is None and resolved_cv_text is not None and resolved_jd_text is not None:
                    extract_from_texts = getattr(self._extractor, "extract_unified_from_texts", None)
                    if callable(extract_from_texts):
                        unified_response = await extract_from_texts(
                            cv_text=resolved_cv_text,
                            jd_text=resolved_jd_text,
                            cv_filename=cv_filename,
                            jd_filename=jd_filename,
                        )
                    else:
                        from io import BytesIO
                        with BytesIO(resolved_cv_text.encode("utf-8")) as cv_buf, BytesIO(resolved_jd_text.encode("utf-8")) as jd_buf:
                            unified_response = await self._extractor.extract_unified_from_files(
                                cv_file=UploadFile(cv_buf, filename=cv_filename),
                                jd_file=UploadFile(jd_buf, filename=jd_filename),
                            )
                else:
                    unified_response = await self._extractor.extract_unified_from_files(
                        cv_file=cv_file,
                        jd_file=jd_file,
                    )
            except Exception as error:
                duration = (time.perf_counter() - started_at) * 1000.0
                raise PipelineExtractionError(error, duration) from error

        return PipelineExtractionOutcome(
            unified_response=unified_response,
            matched_pair_id=matched_pair_id,
            cv_text=resolved_cv_text,
            jd_text=resolved_jd_text,
            duration_ms=(time.perf_counter() - started_at) * 1000.0,
        )
