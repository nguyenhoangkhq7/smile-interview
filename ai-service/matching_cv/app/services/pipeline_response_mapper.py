"""Maps completed pipeline stage outputs to the internal API response DTOs."""
import hashlib
from typing import List, Tuple

from matching_cv.app.schemas.pipeline import (
    CandidatePairSummary,
    DocumentExtractionDetails,
    DocumentMetadata,
    PipelineDocumentSummary,
    PipelineExtractionSummary,
    PipelineSemanticRepresentation,
)
from matching_cv.app.schemas.semantic_representation import SemanticRepresentationResponse
from matching_cv.app.schemas.unified_skill_extraction import DocumentUnifiedResult, UnifiedExtractFileResponse
from matching_cv.app.core.embedding_contract import PINNED_SBERT_MODEL_ID, PINNED_SBERT_REVISION


def _document_metadata(
    document: DocumentUnifiedResult | None, text: str, filename: str, extension: str,
) -> DocumentMetadata:
    return DocumentMetadata(
        filename=document.filename if document and document.filename else filename,
        file_type="pdf" if extension == ".pdf" else "txt",
        character_count=len(text),
        word_count=len(text.split()),
        total_pages=None,
        text_sha256=document.text_sha256 if document and document.text_sha256 else hashlib.sha256(text.encode()).hexdigest(),
    )


def _extraction_details(
    document: DocumentUnifiedResult | None, counts: tuple[int, int] | None, include_details: bool,
) -> DocumentExtractionDetails:
    explicit = document.explicit if document else None
    validation = document.validation if document else None
    return DocumentExtractionDetails(
        explicit_count=counts[0] if counts is not None else len(explicit.skills) if explicit else 0,
        implicit_count=counts[1] if counts is not None else len(validation.accepted_implicit_skills) if validation else 0,
        duplicate_count=len(validation.duplicate_implicit_skills) if validation else 0,
        rejected_implicit_count=len(validation.rejected_implicit_skills) if validation else 0,
        explicit_skills=[skill.model_dump() for skill in explicit.skills] if include_details and explicit else None,
        accepted_implicit_skills=[skill.model_dump() for skill in validation.accepted_implicit_skills] if include_details and validation else None,
        duplicate_implicit_skills=[skill.model_dump() for skill in validation.duplicate_implicit_skills] if include_details and validation else None,
        rejected_implicit_skills=[skill.model_dump() for skill in validation.rejected_implicit_skills] if include_details and validation else None,
    )


class PipelineResponseMapper:
    """Pure mapping helpers for internal pipeline response data."""

    @staticmethod
    def document_summary(
        unified_response: UnifiedExtractFileResponse,
        *,
        cv_filename: str,
        jd_filename: str,
        cv_extension: str,
        jd_extension: str,
    ) -> Tuple[str, str, PipelineDocumentSummary]:
        cv_doc, jd_doc = unified_response.cv, unified_response.jd
        cv_text = cv_doc.raw_text or "" if cv_doc else ""
        jd_text = jd_doc.raw_text or "" if jd_doc else ""
        summary = PipelineDocumentSummary(
            cv=_document_metadata(cv_doc, cv_text, cv_filename, cv_extension),
            jd=_document_metadata(jd_doc, jd_text, jd_filename, jd_extension),
        )
        return cv_text, jd_text, summary

    @staticmethod
    def extraction_summary(
        unified_response: UnifiedExtractFileResponse,
        *,
        include_details: bool,
    ) -> PipelineExtractionSummary:
        summary = unified_response.summary
        cv = _extraction_details(
            unified_response.cv, (summary.cv_explicit_count, summary.cv_implicit_count) if summary else None,
            include_details,
        )
        jd = _extraction_details(
            unified_response.jd, (summary.jd_explicit_count, summary.jd_implicit_count) if summary else None,
            include_details,
        )
        return PipelineExtractionSummary(
            cv=cv,
            jd=jd,
            total_unique_skills=(
                summary.total_unique_skills if summary
                else cv.explicit_count + cv.implicit_count + jd.explicit_count + jd.implicit_count
            ),
            duplicate_count=summary.duplicate_count if summary else cv.duplicate_count + jd.duplicate_count,
        )

    @staticmethod
    def semantic_representation_summary(
        response: SemanticRepresentationResponse,
        *,
        top_k: int,
        include_embeddings: bool,
    ) -> PipelineSemanticRepresentation:
        candidate_pairs: List[CandidatePairSummary] = []
        retrievals = (response.top_k_retrievals or {}).get("cv_skills_to_jd_skills") or []
        for retrieval in retrievals:
            for candidate in retrieval.candidates:
                candidate_pairs.append(
                    CandidatePairSummary(
                        source_skill_id=retrieval.query_id,
                        source_label=retrieval.query_label,
                        target_skill_id=candidate.target_id,
                        target_label=candidate.target_label,
                        cosine_similarity=round(float(candidate.cosine_similarity), 4),
                        rank=candidate.rank,
                    )
                )

        return PipelineSemanticRepresentation(
            top_k=top_k,
            model_id=PINNED_SBERT_MODEL_ID,
            model_revision=PINNED_SBERT_REVISION,
            cv_skills_encoded=len(response.cv_skill_embeddings),
            jd_skills_encoded=len(response.jd_skill_embeddings),
            cv_evidences_encoded=len(response.cv_evidence_embeddings),
            jd_requirements_encoded=len(response.jd_requirement_embeddings),
            candidate_pairs_count=len(candidate_pairs),
            candidate_pairs=candidate_pairs,
            cv_embeddings=(
                [embedding.model_dump() for embedding in response.cv_skill_embeddings]
                if include_embeddings
                else None
            ),
            jd_embeddings=(
                [embedding.model_dump() for embedding in response.jd_skill_embeddings]
                if include_embeddings
                else None
            ),
        )
