"""Unified skill extraction service orchestrating explicit and implicit pipelines."""
import asyncio
from collections import OrderedDict
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

from fastapi import HTTPException, UploadFile, status

from app.stage_checkpoint import refresh_job_id
from matching_cv.app.core.config import settings
from matching_cv.app.schemas.implicit_skill_extraction import (
    ImplicitExtractedSkill,
    ImplicitExtractionResult,
)
from matching_cv.app.schemas.skill_extraction import ExtractionResult
from matching_cv.app.schemas.unified_skill_extraction import (
    DocumentUnifiedResult,
    DocumentValidationResult,
    DuplicateImplicitSkill,
    ImplicitEvidenceVerification,
    PipelineError,
    UnifiedExtractFileResponse,
    UnifiedExtractionSummary,
)
from matching_cv.app.services.document_parser import document_parser_service
from matching_cv.app.services.implicit_evidence_verifier import ImplicitEvidenceVerifier
from matching_cv.app.services.implicit_skill_postprocessor import implicit_skill_postprocessor
from matching_cv.app.services.llm_service import llm_service
from matching_cv.app.services.skill_postprocessor import skill_postprocessor

logger = logging.getLogger(__name__)


def normalize_skill_name(text: str) -> str:
    """Normalize skill name for robust string comparison (alphanumeric, casefolded)."""
    return re.sub(r"[^\w]+|_+", " ", text.casefold()).strip()


def deduplicate_explicit_implicit(
    explicit_result: Optional[ExtractionResult],
    implicit_result: Optional[ImplicitExtractionResult],
    validation_policy: str = "dedup_plus_evidence_verification",
    document_type: str = "CV",
) -> DocumentValidationResult:
    """
    Perform conservative explicit/implicit semantic deduplication and evidence validity verification.

    Layer A (Deduplication):
    - Explicit skills take precedence over semantically equivalent implicit skills.
    - If canonical skill_id matches exactly -> mark as duplicate (exact_canonical_id).
    - If normalized label matches normalized surface form -> mark as duplicate (surface_form_match).
    - If slug of label matches slug of any surface form -> mark as duplicate (surface_form_match).
    - Preserves distinct skills that are merely related through technology or parent/child links.

    Layer B (Evidence Validity Verification):
    - Evaluates groundedness of inferred skills in document evidence snippets/reasoning.
    - Prevents overclaiming specific regulatory standards (HIPAA, GDPR) from general domain context.
    - Prevents exaggerating client delivery into stakeholder management responsibilities.
    - Preserves legitimate technical engineering competencies.
    """
    if not implicit_result or not implicit_result.skills:
        return DocumentValidationResult(
            status="completed",
            validation_origin="original",
            validation_policy=validation_policy,
            duplicate_implicit_skills=[],
            accepted_implicit_skills=[],
            rejected_implicit_skills=[],
            evidence_verifications=[],
        )

    # Stage B5: Drop items whose snippets have null start/end/section (non-verbatim)
    # before validation instead of reaching "quarantined".
    verbatim_implicit_skills: List[ImplicitExtractedSkill] = []
    for imp_skill in implicit_result.skills:
        has_null_snippet = False
        for ev in imp_skill.evidences or []:
            if not ev.snippets:
                has_null_snippet = True
                break
            for snip in ev.snippets:
                if (
                    not snip.verbatim_ok
                    and (snip.start is None or snip.end is None or snip.section is None)
                ):
                    has_null_snippet = True
                    break
            if has_null_snippet:
                break
        if not has_null_snippet:
            verbatim_implicit_skills.append(imp_skill)

    if not verbatim_implicit_skills:
        return DocumentValidationResult(
            status="completed",
            validation_origin="original",
            validation_policy=validation_policy,
            duplicate_implicit_skills=[],
            accepted_implicit_skills=[],
            rejected_implicit_skills=[],
            evidence_verifications=[],
        )

    has_explicit_skills = bool(explicit_result and explicit_result.skills)
    has_non_skills = bool(explicit_result and getattr(explicit_result, "non_skill_entities", None))

    if not has_explicit_skills and not has_non_skills:
        explicit_result = None

    # Build lookup mappings from the explicit skills
    # 1. Exact canonical skill_ids: id.lower() -> (canonical_id, display_name)
    explicit_ids: Dict[str, Tuple[str, str]] = {}
    # 2. Normalized surface forms: norm_sf -> (canonical_id, surface_form)
    explicit_surface_forms: Dict[str, Tuple[str, str]] = {}
    # 3. Slugs of all surface forms: slug -> (canonical_id, surface_form)
    explicit_slugs: Dict[str, Tuple[str, str]] = {}

    for exp_skill in (explicit_result.skills if explicit_result else []):
        first_sf = exp_skill.surface_forms[0] if exp_skill.surface_forms else exp_skill.skill_id
        explicit_ids[exp_skill.skill_id.lower()] = (exp_skill.skill_id, first_sf)

        for sf in exp_skill.surface_forms:
            norm_sf = normalize_skill_name(sf)
            if norm_sf:
                explicit_surface_forms[norm_sf] = (exp_skill.skill_id, sf)
            slug = skill_postprocessor.slugify_skill(sf)
            if slug:
                explicit_slugs[slug] = (exp_skill.skill_id, sf)

        for ev in exp_skill.evidences:
            if ev.surface_form:
                norm_sf = normalize_skill_name(ev.surface_form)
                if norm_sf:
                    explicit_surface_forms[norm_sf] = (exp_skill.skill_id, ev.surface_form)
                slug = skill_postprocessor.slugify_skill(ev.surface_form)
                if slug:
                    explicit_slugs[slug] = (exp_skill.skill_id, ev.surface_form)

    # Stage B1: Collect normalized non_skill_entities strings for leakage rejection
    non_skill_norms: List[Tuple[str, str]] = []  # (normalized_form, display_form)
    seen_ns_norms: Set[str] = set()
    for ns_entity in getattr(explicit_result, "non_skill_entities", []) or []:
        candidates_sf: List[str] = []
        if getattr(ns_entity, "surface_forms", None):
            candidates_sf.extend(ns_entity.surface_forms)
        for ev in getattr(ns_entity, "evidences", []) or []:
            if getattr(ev, "surface_form", None):
                candidates_sf.append(ev.surface_form)
        if getattr(ns_entity, "skill_id", None):
            candidates_sf.append(ns_entity.skill_id)
        for sf in candidates_sf:
            n_sf = normalize_skill_name(sf)
            if n_sf and n_sf not in seen_ns_norms:
                seen_ns_norms.add(n_sf)
                non_skill_norms.append((n_sf, sf))

    duplicate_list: List[DuplicateImplicitSkill] = []
    layer_a_accepted: List[ImplicitExtractedSkill] = []
    layer_a_rejected_non_skill: List[ImplicitExtractedSkill] = []
    layer_a_verifications_non_skill: List[ImplicitEvidenceVerification] = []

    for imp_skill in verbatim_implicit_skills:
        matched_info: Optional[Tuple[str, str, str]] = None  # (exp_id, exp_sf, reason)

        # Check 1: Canonical skill_id exact match
        imp_id_lower = imp_skill.skill_id.lower()
        if imp_id_lower in explicit_ids:
            exp_id, exp_sf = explicit_ids[imp_id_lower]
            matched_info = (exp_id, exp_sf, "exact_canonical_id")

        # Check 2: Normalized label match against explicit surface forms
        norm_imp_label = normalize_skill_name(imp_skill.label)
        if not matched_info:
            if norm_imp_label in explicit_surface_forms:
                exp_id, exp_sf = explicit_surface_forms[norm_imp_label]
                matched_info = (exp_id, exp_sf, "surface_form_match")

        # Check 3: Slugified label match against explicit slugs
        if not matched_info:
            imp_slug = skill_postprocessor.slugify_skill(imp_skill.label)
            if imp_slug in explicit_slugs:
                exp_id, exp_sf = explicit_slugs[imp_slug]
                matched_info = (exp_id, exp_sf, "surface_form_match")

        # Check 3b: Multi-token subset match (e.g. explicit "database design" vs implicit "Database Schema Design")
        if not matched_info and norm_imp_label:
            imp_tokens = set(norm_imp_label.split())
            if len(imp_tokens) >= 2:
                for norm_exp_sf, (exp_id, exp_sf) in explicit_surface_forms.items():
                    exp_tokens = set(norm_exp_sf.split())
                    if len(exp_tokens) >= 2 and (
                        (exp_tokens.issubset(imp_tokens) and len(imp_tokens) - len(exp_tokens) <= 1)
                        or (imp_tokens.issubset(exp_tokens) and len(exp_tokens) - len(imp_tokens) <= 1)
                    ):
                        matched_info = (exp_id, exp_sf, "surface_form_match")
                        break

        if matched_info:
            exp_id, exp_sf, reason = matched_info
            duplicate_list.append(
                DuplicateImplicitSkill(
                    skill_id=imp_skill.skill_id,
                    label=imp_skill.label,
                    category=imp_skill.category_raw or imp_skill.category,
                    matched_explicit_skill_id=exp_id,
                    matched_explicit_surface_form=exp_sf,
                    duplicate_reason=reason,
                    original_inference=imp_skill,
                )
            )
            continue

        # Check 4 (Stage B1): Reject if normalized label matches or contains any non_skill_entities item
        matched_ns: Optional[str] = None
        if norm_imp_label and non_skill_norms:
            for n_ns, orig_ns in non_skill_norms:
                if norm_imp_label == n_ns or n_ns in norm_imp_label:
                    matched_ns = orig_ns
                    break

        if imp_skill.category == "Domain Knowledge":
            rejection_reason = "Domain expertise must be stated explicitly in the source document."
        elif matched_ns is not None:
            rejection_reason = (
                f"Rejected by Stage B1 leakage guard: implicit label '{imp_skill.label}' "
                f"matches or contains non_skill_entities item '{matched_ns}'."
            )
        else:
            layer_a_accepted.append(imp_skill)
            continue

        layer_a_rejected_non_skill.append(imp_skill)
        layer_a_verifications_non_skill.append(
            ImplicitEvidenceVerification(
                skill_id=imp_skill.skill_id,
                original_label=imp_skill.label,
                assessment="unsupported",
                assessment_reason=rejection_reason,
                is_accepted=False,
                confidence=0.0,
                skill_name=imp_skill.label,
                document_type="JD" if document_type.upper() == "JD" else "CV",
                support_status="unsupported",
                support_reason=rejection_reason,
                confidence_normalized=0.0,
                acceptance_decision="rejected",
            )
        )

    # Layer B: Evidence Validity Verification
    if validation_policy == "dedup_plus_evidence_verification":
        accepted_skills, rejected_skills, verifications = ImplicitEvidenceVerifier.verify_candidates(
            layer_a_accepted, explicit_result=explicit_result, document_type=document_type
        )
        rejected_skills = layer_a_rejected_non_skill + rejected_skills
        verifications = layer_a_verifications_non_skill + verifications
    else:
        accepted_skills = layer_a_accepted
        rejected_skills = layer_a_rejected_non_skill
        verifications = layer_a_verifications_non_skill

    return DocumentValidationResult(
        status="completed",
        validation_origin="original",
        validation_policy=validation_policy,
        duplicate_implicit_skills=duplicate_list,
        accepted_implicit_skills=accepted_skills,
        rejected_implicit_skills=rejected_skills,
        evidence_verifications=verifications,
    )


class _DocumentExtractionCache:
    """Thread-safe bounded LRU cache for single-document unified skill extraction."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: "OrderedDict[Tuple[Any, ...], DocumentUnifiedResult]" = OrderedDict()

    def get(self, key: Tuple[Any, ...], filename: str) -> Optional[DocumentUnifiedResult]:
        with self._lock:
            cached = self._entries.get(key)
            if cached is None:
                return None
            self._entries.move_to_end(key)
            cloned = cached.model_copy(deep=True)
            cloned.filename = filename
            return cloned

    def put(self, key: Tuple[Any, ...], value: DocumentUnifiedResult, max_size: int) -> None:
        if max_size <= 0:
            return
        with self._lock:
            self._entries[key] = value.model_copy(deep=True)
            self._entries.move_to_end(key)
            while len(self._entries) > max_size:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


class UnifiedSkillService:
    """Orchestration service for unified explicit and implicit skill extraction."""

    def __init__(self) -> None:
        self._doc_cache = _DocumentExtractionCache()

    def clear_document_cache(self) -> None:
        """Clear in-memory document-level extraction cache."""
        self._doc_cache.clear()

    @staticmethod
    def _is_implicit_enabled(document_type: Literal["CV", "JD"]) -> bool:
        if document_type.upper() == "JD":
            return bool(settings.IMPLICIT_ENABLED_FOR_JD)
        return bool(settings.IMPLICIT_ENABLED_FOR_CV)

    def _build_doc_cache_key(
        self,
        *,
        text_sha256: str,
        document_type: Literal["CV", "JD"],
        implicit_enabled: bool,
    ) -> Tuple[Any, ...]:
        return (
            refresh_job_id.get(),
            text_sha256,
            document_type.upper(),
            str(settings.OPENROUTER_MODEL or ""),
            settings.MATCHING_CV_FALLBACK_MODEL,
            bool(settings.MATCHING_CV_DSPY_EXPLICIT_ENABLED),
            bool(settings.MATCHING_CV_DSPY_COMPACT_MODE),
            bool(implicit_enabled),
            bool(settings.ROUTE_DOMAIN_TO_SKILLS),
        )

    async def _process_single_text(
        self,
        raw_text: str,
        filename: str,
        document_type: Literal["CV", "JD"],
        run_id: str,
        timings: Dict[str, float],
    ) -> Tuple[Optional[DocumentUnifiedResult], List[PipelineError]]:
        """Run explicit, optional implicit, and deduplication on already-cleaned document text."""
        errors: List[PipelineError] = []
        doc_prefix = document_type.lower()

        from matching_cv.app.services.extraction_recovery import (
            explicit_recovery_diag_var,
            implicit_recovery_diag_var,
            last_recovery_diag_var,
            request_stage_context_var,
        )
        explicit_recovery_diag_var.set(None)
        implicit_recovery_diag_var.set(None)
        last_recovery_diag_var.set(None)
        request_stage_context_var.set(None)

        if len(raw_text.strip()) < 20:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Nội dung văn bản từ tệp '{filename}' quá ngắn "
                    "(dưới 20 ký tự) để có thể phân tích và trích xuất kỹ năng."
                ),
            )

        text_sha256 = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        implicit_enabled = self._is_implicit_enabled(document_type)
        cache_key = self._build_doc_cache_key(
            text_sha256=text_sha256,
            document_type=document_type,
            implicit_enabled=implicit_enabled,
        )

        if settings.MATCHING_CV_DOC_CACHE_ENABLED:
            cached_doc = self._doc_cache.get(cache_key, filename=filename)
            if cached_doc is not None:
                timings[f"{doc_prefix}_cache_hit"] = 1.0
                timings[f"{doc_prefix}_explicit_ms"] = 0.0
                timings[f"{doc_prefix}_implicit_ms"] = 0.0
                timings[f"{doc_prefix}_validation_ms"] = 0.0
                logger.info(f"[{run_id}] Document extraction cache hit for {document_type} ({text_sha256[:12]})")
                return cached_doc, errors

        # Phase 2: Explicit Skill Extraction
        t_exp_start = time.perf_counter()
        explicit_result: Optional[ExtractionResult] = None
        try:
            raw_explicit = await llm_service.extract_explicit_skills(
                text=raw_text,
                document_type=document_type,
            )
            explicit_result = skill_postprocessor.process_extraction(
                raw_result=raw_explicit,
                text=raw_text,
                filename=filename,
                document_type=document_type,
                ground_coordinated_mentions=True,
            )
        except Exception as exc:
            logger.error(
                f"[{run_id}] Explicit extraction failed for {document_type}: {exc}",
                exc_info=True,
            )
            errors.append(
                PipelineError(
                    document=document_type,
                    stage="explicit_extraction",
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            )

        exp_duration = (time.perf_counter() - t_exp_start) * 1000
        timings[f"{doc_prefix}_explicit_ms"] = round(exp_duration, 2)

        # Phase 3: Implicit Skill Extraction (contextualized with explicit result)
        t_imp_start = time.perf_counter()
        implicit_result: Optional[ImplicitExtractionResult] = None
        if not implicit_enabled:
            implicit_result = implicit_skill_postprocessor.process_extraction(
                raw_result={"implicit_skills": []},
                text=raw_text,
                filename=filename,
                document_type=document_type,
            )
        else:
            try:
                raw_implicit = await llm_service.extract_implicit_skills(
                    text=raw_text,
                    document_type=document_type,
                    explicit_result=explicit_result,
                )
                implicit_result = implicit_skill_postprocessor.process_extraction(
                    raw_result=raw_implicit,
                    text=raw_text,
                    filename=filename,
                    document_type=document_type,
                )
            except Exception as exc:
                logger.error(
                    f"[{run_id}] Implicit extraction failed for {document_type}: {exc}",
                    exc_info=True,
                )
                errors.append(
                    PipelineError(
                        document=document_type,
                        stage="implicit_extraction",
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                )

        imp_duration = (time.perf_counter() - t_imp_start) * 1000
        timings[f"{doc_prefix}_implicit_ms"] = round(imp_duration, 2)

        # Phase 4: Validation & Deduplication
        t_val_start = time.perf_counter()
        validation_result: DocumentValidationResult
        try:
            validation_result = deduplicate_explicit_implicit(
                explicit_result=explicit_result,
                implicit_result=implicit_result,
                document_type=document_type,
            )
        except Exception as exc:
            logger.error(
                f"[{run_id}] Validation/deduplication failed for {document_type}: {exc}",
                exc_info=True,
            )
            errors.append(
                PipelineError(
                    document=document_type,
                    stage="validation",
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            )
            validation_result = DocumentValidationResult()

        val_duration = (time.perf_counter() - t_val_start) * 1000
        timings[f"{doc_prefix}_validation_ms"] = round(val_duration, 2)

        doc_result = DocumentUnifiedResult(
            filename=filename,
            document_type=document_type,
            text_sha256=text_sha256,
            raw_text=raw_text,
            explicit=explicit_result,
            implicit=implicit_result,
            validation=validation_result,
        )

        if settings.MATCHING_CV_DOC_CACHE_ENABLED and explicit_result is not None and not errors:
            self._doc_cache.put(cache_key, doc_result, max_size=settings.MATCHING_CV_DOC_CACHE_MAX_SIZE)

        return doc_result, errors

    async def _process_single_document(
        self,
        upload_file: UploadFile,
        document_type: Literal["CV", "JD"],
        run_id: str,
        timings: Dict[str, float],
    ) -> Tuple[Optional[DocumentUnifiedResult], List[PipelineError]]:
        """
        Execute full extraction pipeline on a single document:
        1. Parse document once.
        2. Extract explicit skills on raw text.
        3. Extract implicit skills on raw text with explicit context (if enabled).
        4. Deduplicate implicit skills against explicit skills.
        """
        doc_prefix = document_type.lower()

        # Phase 1: Parse Document
        t_parse_start = time.perf_counter()
        try:
            doc_data = await document_parser_service.parse_file(upload_file)
        except HTTPException as http_exc:
            # Let format validation / 400 errors bubble up if requested
            raise http_exc
        except Exception as exc:
            logger.error(
                f"[{run_id}] Failed parsing {document_type} file '{upload_file.filename}': {exc}",
                exc_info=True,
            )
            return None, [
                PipelineError(
                    document=document_type,
                    stage="parse",
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            ]

        parse_duration = (time.perf_counter() - t_parse_start) * 1000
        timings[f"parse_{doc_prefix}_ms"] = round(parse_duration, 2)

        return await self._process_single_text(
            raw_text=doc_data.raw_text,
            filename=doc_data.filename,
            document_type=document_type,
            run_id=run_id,
            timings=timings,
        )

    def _assemble_response(
        self,
        *,
        run_id: str,
        start_time: float,
        timings: Dict[str, float],
        all_errors: List[PipelineError],
        cv_result: Optional[DocumentUnifiedResult],
        jd_result: Optional[DocumentUnifiedResult],
        requested_docs: int,
    ) -> UnifiedExtractFileResponse:
        total_duration = (time.perf_counter() - start_time) * 1000
        timings["total_execution_ms"] = round(total_duration, 2)

        cv_exp_count = len(cv_result.explicit.skills) if (cv_result and cv_result.explicit) else 0
        cv_imp_count = len(cv_result.validation.accepted_implicit_skills) if cv_result else 0
        jd_exp_count = len(jd_result.explicit.skills) if (jd_result and jd_result.explicit) else 0
        jd_imp_count = len(jd_result.validation.accepted_implicit_skills) if jd_result else 0

        dup_count = 0
        if cv_result:
            dup_count += len(cv_result.validation.duplicate_implicit_skills)
        if jd_result:
            dup_count += len(jd_result.validation.duplicate_implicit_skills)

        unique_canonical_ids: Set[str] = set()
        if cv_result and cv_result.explicit:
            for s in cv_result.explicit.skills:
                unique_canonical_ids.add(s.skill_id)
        if cv_result and cv_result.validation:
            for s in cv_result.validation.accepted_implicit_skills:
                unique_canonical_ids.add(s.skill_id)
        if jd_result and jd_result.explicit:
            for s in jd_result.explicit.skills:
                unique_canonical_ids.add(s.skill_id)
        if jd_result and jd_result.validation:
            for s in jd_result.validation.accepted_implicit_skills:
                unique_canonical_ids.add(s.skill_id)

        succeeded_docs = 0
        if cv_result is not None and cv_result.explicit is not None:
            succeeded_docs += 1
        if jd_result is not None and jd_result.explicit is not None:
            succeeded_docs += 1

        if not all_errors and succeeded_docs == requested_docs:
            status_val: Literal["completed", "partial_success", "failed"] = "completed"
        elif succeeded_docs > 0:
            status_val = "partial_success"
        else:
            status_val = "failed"

        summary = UnifiedExtractionSummary(
            cv_explicit_count=cv_exp_count,
            cv_implicit_count=cv_imp_count,
            jd_explicit_count=jd_exp_count,
            jd_implicit_count=jd_imp_count,
            duplicate_count=dup_count,
            total_unique_skills=len(unique_canonical_ids),
            execution_time_ms=round(total_duration, 2),
            timings_ms=timings,
        )

        logger.info(
            f"[{run_id}] Unified extraction finished: status='{status_val}', "
            f"CV explicit={cv_exp_count}, implicit={cv_imp_count}; "
            f"JD explicit={jd_exp_count}, implicit={jd_imp_count}; "
            f"duplicates={dup_count}, unique={len(unique_canonical_ids)}, "
            f"duration={total_duration:.1f}ms, errors={len(all_errors)}"
        )

        return UnifiedExtractFileResponse(
            run_id=run_id,
            status=status_val,
            cv=cv_result,
            jd=jd_result,
            cv_text=cv_result.raw_text if cv_result else None,
            jd_text=jd_result.raw_text if jd_result else None,
            summary=summary,
            errors=all_errors,
        )

    async def extract_unified_from_texts(
        self,
        *,
        cv_text: Optional[str] = None,
        jd_text: Optional[str] = None,
        cv_filename: str = "candidate.txt",
        jd_filename: str = "job-description.txt",
    ) -> UnifiedExtractFileResponse:
        """Extract skills directly from CV and/or JD raw texts in parallel."""
        run_id = str(uuid.uuid4())
        start_time = time.perf_counter()
        timings: Dict[str, float] = {}
        all_errors: List[PipelineError] = []

        cleaned_cv = document_parser_service.clean_extracted_text(cv_text) if cv_text else None
        cleaned_jd = document_parser_service.clean_extracted_text(jd_text) if jd_text else None

        if not cleaned_cv and not cleaned_jd:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng cung cấp nội dung CV hoặc JD.",
            )

        tasks: List[Tuple[str, Any]] = []
        if cleaned_cv:
            tasks.append((
                "CV",
                self._process_single_text(
                    raw_text=cleaned_cv,
                    filename=cv_filename,
                    document_type="CV",
                    run_id=run_id,
                    timings=timings,
                ),
            ))
        if cleaned_jd:
            tasks.append((
                "JD",
                self._process_single_text(
                    raw_text=cleaned_jd,
                    filename=jd_filename,
                    document_type="JD",
                    run_id=run_id,
                    timings=timings,
                ),
            ))

        outcomes = await asyncio.gather(*(coro for _, coro in tasks))
        cv_result: Optional[DocumentUnifiedResult] = None
        jd_result: Optional[DocumentUnifiedResult] = None
        for (doc_type, _), (doc_res, doc_errs) in zip(tasks, outcomes):
            if doc_type == "CV":
                cv_result = doc_res
            else:
                jd_result = doc_res
            all_errors.extend(doc_errs)

        return self._assemble_response(
            run_id=run_id,
            start_time=start_time,
            timings=timings,
            all_errors=all_errors,
            cv_result=cv_result,
            jd_result=jd_result,
            requested_docs=len(tasks),
        )

    async def extract_unified_from_files(
        self,
        cv_file: Optional[UploadFile] = None,
        jd_file: Optional[UploadFile] = None,
        file: Optional[UploadFile] = None,
        document_type: Optional[str] = None,
    ) -> UnifiedExtractFileResponse:
        """
        Main entry point for unified extraction. Processes CV and/or JD files in parallel.
        """
        run_id = str(uuid.uuid4())
        start_time = time.perf_counter()
        timings: Dict[str, float] = {}
        all_errors: List[PipelineError] = []

        logger.info(f"[{run_id}] Starting unified extraction request...")

        # Resolve files with backward compatibility for legacy 'file' parameter
        effective_cv = cv_file if (cv_file is not None and cv_file.filename) else None
        effective_jd = jd_file if (jd_file is not None and jd_file.filename) else None

        if effective_cv is None and effective_jd is None and file is not None and file.filename:
            doc_type_normalized = (document_type or "CV").strip().upper()
            if "JD" in doc_type_normalized:
                effective_jd = file
            else:
                effective_cv = file

        if effective_cv is None and effective_jd is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Vui lòng tải lên ít nhất một tệp tin thông qua tham số "
                    "'cv_file' (file CV) hoặc 'jd_file' (file JD)."
                ),
            )

        tasks: List[Tuple[str, Any]] = []
        if effective_cv is not None:
            tasks.append((
                "CV",
                self._process_single_document(
                    upload_file=effective_cv,
                    document_type="CV",
                    run_id=run_id,
                    timings=timings,
                ),
            ))
        if effective_jd is not None:
            tasks.append((
                "JD",
                self._process_single_document(
                    upload_file=effective_jd,
                    document_type="JD",
                    run_id=run_id,
                    timings=timings,
                ),
            ))

        outcomes = await asyncio.gather(*(coro for _, coro in tasks))
        cv_result: Optional[DocumentUnifiedResult] = None
        jd_result: Optional[DocumentUnifiedResult] = None
        for (doc_kind, _), (doc_res, doc_errs) in zip(tasks, outcomes):
            if doc_kind == "CV":
                cv_result = doc_res
            else:
                jd_result = doc_res
            all_errors.extend(doc_errs)

        return self._assemble_response(
            run_id=run_id,
            start_time=start_time,
            timings=timings,
            all_errors=all_errors,
            cv_result=cv_result,
            jd_result=jd_result,
            requested_docs=len(tasks),
        )


unified_skill_service = UnifiedSkillService()
