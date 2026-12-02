"""Job-Level Salience Scorer (Component F).

Estimates S_job(skill) by combining:
1. SBERT semantic similarity between skill and the canonical Job Title.
2. SBERT semantic similarity between skill and the requirements centroid vector.
3. Leave-One-Out (LOO) centroid calculation to eliminate self-influence.

Strict invariants:
- If Job Title is available:
    S_job = config.job_title_weight * title_sim + config.job_req_weight * req_sim
- If Job Title is unavailable:
    S_job = req_sim (renormalized to 100% requirements centroid) with is_title_available = False.
- Raw cosine is linearly mapped to [0, 1] via (cos + 1.0) / 2.0.
- Preserves both full requirements similarity and LOO similarity in JobSalienceResult.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import numpy as np

from matching_cv.app.services.semantic_embedding_service import semantic_embedding_service
from matching_cv.research.skill_importance.config import JSIConfig, default_jsi_config
from matching_cv.research.skill_importance.models import JobSalienceResult


@dataclass(frozen=True)
class SalienceContext:
    """Immutable per-request context eliminating race conditions on singleton scorer instances."""

    job_title: Optional[str]
    title_embedding: Optional[np.ndarray]
    requirement_sentences: Tuple[str, ...]
    req_embeddings: Optional[np.ndarray]
    full_centroid: Optional[np.ndarray]


class JobSalienceScorer:
    """Estimates the macro-level salience of a skill relative to the entire job."""

    def __init__(self, config: Optional[JSIConfig] = None) -> None:
        self.config = config or default_jsi_config
        self._sbert_override: Optional[Any] = None

        # Legacy single-threaded context state (used only when prepare_context() is invoked directly)
        self._job_title: Optional[str] = None
        self._title_embedding: Optional[np.ndarray] = None
        self._requirement_sentences: List[str] = []
        self._req_embeddings: Optional[np.ndarray] = None  # Shape: (N, 768)
        self._full_centroid: Optional[np.ndarray] = None    # Shape: (768,)

    @property
    def sbert(self) -> Any:
        if self._sbert_override is not None:
            return self._sbert_override
        return semantic_embedding_service._get_model()

    @sbert.setter
    def sbert(self, value: Any) -> None:
        self._sbert_override = value

    def build_context(
        self,
        job_title: Optional[str],
        requirement_sentences: Sequence[str],
        precomputed_embeddings: Optional[Dict[str, np.ndarray]] = None,
    ) -> SalienceContext:
        """Build an immutable thread-safe SalienceContext with batched SBERT encoding."""
        clean_title = job_title.strip() if job_title else None
        valid_sentences = [s.strip() for s in requirement_sentences if s and len(s.strip()) > 3]

        emb_lookup: Dict[str, np.ndarray] = dict(precomputed_embeddings or {})
        texts_to_encode: List[str] = []
        seen_missing: Set[str] = set()

        if clean_title and clean_title not in emb_lookup and clean_title not in seen_missing:
            texts_to_encode.append(clean_title)
            seen_missing.add(clean_title)
        for sent in valid_sentences:
            if sent not in emb_lookup and sent not in seen_missing:
                texts_to_encode.append(sent)
                seen_missing.add(sent)

        if texts_to_encode:
            encoded = self.sbert.encode(texts_to_encode, normalize_embeddings=True)
            for txt, vec in zip(texts_to_encode, encoded):
                emb_lookup[txt] = np.asarray(vec, dtype=np.float32)

        title_embedding = emb_lookup.get(clean_title) if clean_title else None
        if valid_sentences:
            req_embeddings = np.stack([emb_lookup[s] for s in valid_sentences], axis=0).astype(np.float32)
            raw_centroid = np.mean(req_embeddings, axis=0)
            norm = float(np.linalg.norm(raw_centroid))
            full_centroid = (raw_centroid / norm) if norm > 1e-12 else raw_centroid
        else:
            req_embeddings = None
            full_centroid = None

        return SalienceContext(
            job_title=clean_title,
            title_embedding=title_embedding,
            requirement_sentences=tuple(valid_sentences),
            req_embeddings=req_embeddings,
            full_centroid=full_centroid,
        )

    def prepare_context(
        self,
        job_title: Optional[str],
        requirement_sentences: Sequence[str],
        precomputed_embeddings: Optional[Dict[str, np.ndarray]] = None,
    ) -> SalienceContext:
        """
        Precompute SBERT embeddings for Job Title and requirement sentences.
        Updates instance context for backward compatibility and returns a thread-safe SalienceContext.
        """
        ctx = self.build_context(
            job_title=job_title,
            requirement_sentences=requirement_sentences,
            precomputed_embeddings=precomputed_embeddings,
        )
        self._job_title = ctx.job_title
        self._title_embedding = ctx.title_embedding
        self._requirement_sentences = list(ctx.requirement_sentences)
        self._req_embeddings = ctx.req_embeddings
        self._full_centroid = ctx.full_centroid
        return ctx

    def _compute_loo_centroid(
        self,
        excluded_sentences: Sequence[str],
        context: Optional[SalienceContext] = None,
    ) -> Optional[np.ndarray]:
        """
        Compute Leave-One-Out (LOO) centroid vector by omitting sentences matching excluded_sentences.
        If no sentences remain, falls back to full centroid.
        """
        req_embeddings = context.req_embeddings if context is not None else self._req_embeddings
        req_sentences = context.requirement_sentences if context is not None else self._requirement_sentences
        full_centroid = context.full_centroid if context is not None else self._full_centroid

        if req_embeddings is None or len(req_sentences) == 0:
            return None

        excluded_set: Set[str] = {s.strip().lower() for s in excluded_sentences if s}
        if not excluded_set:
            return full_centroid

        keep_indices: List[int] = [
            i for i, s in enumerate(req_sentences)
            if s.lower() not in excluded_set
        ]

        if not keep_indices:
            return full_centroid

        loo_subset = req_embeddings[keep_indices]
        raw_centroid = np.mean(loo_subset, axis=0)
        norm = float(np.linalg.norm(raw_centroid))
        if norm > 1e-12:
            return raw_centroid / norm
        return raw_centroid

    @staticmethod
    def _cosine_to_sim(v1: np.ndarray, v2: np.ndarray) -> Tuple[float, float]:
        """Compute cosine similarity and map linearly to [0, 1]."""
        dot = float(np.dot(v1, v2))
        n1 = float(np.linalg.norm(v1))
        n2 = float(np.linalg.norm(v2))
        cos = dot / (n1 * n2 + 1e-12)
        cos = max(-1.0, min(1.0, cos))
        sim = max(0.0, min(1.0, (cos + 1.0) / 2.0))
        return cos, sim

    def score_skill(
        self,
        skill_display_name: str,
        evidence_sentences: Optional[Sequence[str]] = None,
        skill_embedding: Optional[np.ndarray] = None,
        context: Optional[SalienceContext] = None,
    ) -> JobSalienceResult:
        """
        Compute Job-level salience for a skill entity.
        Uses explicit SalienceContext when supplied (thread-safe), falling back to instance state.
        """
        title_embedding = context.title_embedding if context is not None else self._title_embedding
        req_embeddings = context.req_embeddings if context is not None else self._req_embeddings
        req_sentences = context.requirement_sentences if context is not None else self._requirement_sentences
        full_centroid = context.full_centroid if context is not None else self._full_centroid

        clean_skill = skill_display_name.strip()
        if skill_embedding is None:
            emb = self.sbert.encode(clean_skill, normalize_embeddings=True)
            skill_vec = np.asarray(emb, dtype=np.float32)
        else:
            skill_vec = np.asarray(skill_embedding, dtype=np.float32)

        # 1. Title Similarity
        is_title_avail = title_embedding is not None
        title_sim: Optional[float] = None
        if is_title_avail:
            _, t_sim = self._cosine_to_sim(skill_vec, title_embedding)
            title_sim = round(t_sim, 6)

        # 2. Requirements Centroid Similarity (Full)
        if full_centroid is not None:
            _, full_req_sim = self._cosine_to_sim(skill_vec, full_centroid)
            req_sim = round(full_req_sim, 6)
        else:
            req_sim = 0.50

        # 3. LOO Requirements Similarity
        loo_req_sim: Optional[float] = None
        if req_embeddings is not None and len(req_sentences) > 0:
            loo_centroid = self._compute_loo_centroid(evidence_sentences or [], context=context)
            if loo_centroid is not None:
                _, loo_sim = self._cosine_to_sim(skill_vec, loo_centroid)
                loo_req_sim = round(loo_sim, 6)

        effective_req_sim = loo_req_sim if loo_req_sim is not None else req_sim

        # 4. Aggregation into S_job
        if is_title_avail and title_sim is not None:
            w_title = self.config.job_title_weight
            w_req = self.config.job_req_weight
            job_score = (w_title * title_sim) + (w_req * effective_req_sim)
        else:
            job_score = effective_req_sim

        job_score = max(0.0, min(1.0, job_score))

        return JobSalienceResult(
            title_similarity=title_sim,
            requirements_similarity=req_sim,
            loo_requirements_similarity=loo_req_sim,
            is_title_available=is_title_avail,
            job_salience=round(job_score, 6),
        )
