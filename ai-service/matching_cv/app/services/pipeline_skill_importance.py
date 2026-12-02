"""Optional JD skill-importance stage for the analyze pipeline."""
import inspect
import logging
from typing import Any, Callable, Dict, Optional, Protocol

import numpy as np

from matching_cv.app.schemas.unified_skill_extraction import UnifiedExtractFileResponse
from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill

logger = logging.getLogger(__name__)


class SkillImportanceEvaluator(Protocol):
    """Interface implemented by the production JD skill-importance evaluator."""

    def evaluate_jd_importance(
        self,
        *,
        jd_text: str,
        explicit_skills: list[dict[str, Any]],
        implicit_skills: list[dict[str, Any]],
        jd_id: str,
        force_enable: bool,
    ) -> Any: ...


class PipelineSkillImportanceStage:
    """Runs the optional importance estimator without failing the main analyze request."""

    def __init__(
        self,
        evaluator_provider: Callable[[], SkillImportanceEvaluator],
        enabled_by_default: bool,
    ) -> None:
        self._evaluator_provider = evaluator_provider
        self._evaluator: Optional[SkillImportanceEvaluator] = None
        self._enabled_by_default = enabled_by_default

    def evaluate(
        self,
        *,
        enabled: Optional[bool],
        unified_response: UnifiedExtractFileResponse,
        jd_text: str,
        fallback_jd_text: Optional[str],
        run_id: str,
        stage3_response: Optional[Any] = None,
    ) -> Optional[Dict[str, Any]]:
        is_enabled = self._enabled_by_default if enabled is None else enabled
        jd_document = unified_response.jd
        if not is_enabled or jd_document is None:
            return None

        try:
            explicit_skills = self._to_payloads(
                jd_document.explicit.skills if jd_document.explicit else []
            )
            implicit_skills = self._to_payloads(
                jd_document.implicit.skills if jd_document.implicit else []
            )
            if self._evaluator is None:
                self._evaluator = self._evaluator_provider()

            eval_kwargs: Dict[str, Any] = {
                "jd_text": jd_text or fallback_jd_text or "",
                "explicit_skills": explicit_skills,
                "implicit_skills": implicit_skills,
                "jd_id": run_id,
                "force_enable": True,
            }
            precomputed = self._extract_precomputed_embeddings(stage3_response)
            if precomputed and self._supports_kwarg(self._evaluator.evaluate_jd_importance, "precomputed_embeddings"):
                eval_kwargs["precomputed_embeddings"] = precomputed

            result = self._evaluator.evaluate_jd_importance(**eval_kwargs)
            return result.model_dump()
        except Exception as error:
            logger.warning(
                f"[{run_id}] Skill importance estimation failed non-fatally: {error}"
            )
            return None

    @staticmethod
    def _supports_kwarg(fn: Callable[..., Any], kwarg: str) -> bool:
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return False
        if kwarg in sig.parameters:
            return True
        return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

    @staticmethod
    def _extract_precomputed_embeddings(stage3_response: Optional[Any]) -> Dict[str, np.ndarray]:
        """Reuse Stage 3 JD skill SBERT embeddings (already L2-normalized) to avoid re-encoding."""
        if stage3_response is None:
            return {}
        records = getattr(stage3_response, "jd_skill_embeddings", None) or []
        emb_map: Dict[str, np.ndarray] = {}
        for rec in records:
            vec = getattr(rec, "vector", None)
            if not vec:
                continue
            arr = np.asarray(vec, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 1e-12:
                arr = arr / norm
            source_text = (getattr(rec, "source_text", None) or "").strip()
            if source_text:
                emb_map[source_text] = arr
            for label in getattr(rec, "associated_skill_names", None) or []:
                clean_label = str(label).strip()
                if clean_label and clean_label not in emb_map:
                    emb_map[clean_label] = arr
        return emb_map

    @staticmethod
    def _to_payloads(skills: list[Any]) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        for skill in skills:
            raw = skill.model_dump() if hasattr(skill, "model_dump") else dict(skill)
            raw_id = raw.get("canonical_skill_id") or raw.get("skill_id") or raw.get("name") or ""
            canonical_id = normalize_canonical_skill(str(raw_id)) or str(raw_id).strip().lower()
            surface_forms = raw.get("surface_forms") or []
            first_surface = next((str(sf).strip() for sf in surface_forms if str(sf).strip()), None)
            display_name = (
                raw.get("skill_display_name")
                or raw.get("label")
                or first_surface
                or raw.get("name")
                or canonical_id
            )
            raw["canonical_skill_id"] = canonical_id
            raw["skill_display_name"] = display_name
            raw.setdefault("name", display_name)
            payloads.append(raw)
        return payloads
