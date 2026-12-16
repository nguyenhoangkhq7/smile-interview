"""Pure JD importance normalization shared by output mapping and graph construction."""
import math
from typing import Any, Dict, Optional

from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill


def _extract_jd_importance_map(
    jd_importance_weights: Optional[Dict[str, float]] = None,
    skill_importance_output: Optional[Any] = None,
) -> Dict[str, float]:
    """Normalize JD skill importance weights w_j in [0.0, 1.0] by canonical skill ID."""
    weights: Dict[str, float] = {}

    def _register(raw_key: Optional[str], raw_val: Any) -> None:
        if not raw_key or raw_val is None or isinstance(raw_val, bool):
            return
        try:
            val = float(raw_val)
        except (TypeError, ValueError):
            return
        if not math.isfinite(val):
            return
        clamped = min(1.0, max(0.0, val))
        clean = str(raw_key).strip()
        norm = normalize_canonical_skill(clean)
        for key in (clean, clean.lower(), norm, norm.lower() if norm else None):
            if key:
                weights[key] = clamped

    if skill_importance_output is not None:
        recs = (
            skill_importance_output.get("records", [])
            if isinstance(skill_importance_output, dict)
            else getattr(skill_importance_output, "records", [])
        )
        for rec in recs or []:
            sk_id = rec.get("skill_id") if isinstance(rec, dict) else getattr(rec, "skill_id", None)
            canon_id = (
                rec.get("canonical_skill_id")
                if isinstance(rec, dict)
                else getattr(rec, "canonical_skill_id", None)
            )
            wt = rec.get("weight") if isinstance(rec, dict) else getattr(rec, "weight", None)
            if wt is None:
                wt = (
                    rec.get("importance_weight")
                    if isinstance(rec, dict)
                    else getattr(rec, "importance_weight", None)
                )
            _register(sk_id, wt)
            _register(canon_id, wt)

    for raw_key, raw_val in (jd_importance_weights or {}).items():
        _register(raw_key, raw_val)

    return weights


def _extract_excluded_jd_cids(skill_importance_output: Optional[Any] = None) -> set[str]:
    """Return canonical JD skill IDs explicitly excluded by JSI (negated or non-competency)."""
    if skill_importance_output is None:
        return set()
    pos_recs = (
        skill_importance_output.get("records", [])
        if isinstance(skill_importance_output, dict)
        else getattr(skill_importance_output, "records", [])
    )
    exc_recs = (
        skill_importance_output.get("excluded_records", [])
        if isinstance(skill_importance_output, dict)
        else getattr(skill_importance_output, "excluded_records", [])
    )
    if not exc_recs or not pos_recs:
        return set()

    positive_cids: set[str] = set()
    for rec in pos_recs:
        raw_id = (
            rec.get("skill_id") or rec.get("canonical_skill_id")
            if isinstance(rec, dict)
            else (getattr(rec, "skill_id", None) or getattr(rec, "canonical_skill_id", None))
        )
        if raw_id:
            positive_cids.add(normalize_canonical_skill(str(raw_id)) or str(raw_id).strip().lower())

    excluded_cids: set[str] = set()
    for rec in exc_recs:
        raw_id = (
            rec.get("skill_id") or rec.get("canonical_skill_id")
            if isinstance(rec, dict)
            else (getattr(rec, "skill_id", None) or getattr(rec, "canonical_skill_id", None))
        )
        if raw_id:
            cid = normalize_canonical_skill(str(raw_id)) or str(raw_id).strip().lower()
            if cid and cid not in positive_cids:
                excluded_cids.add(cid)
    return excluded_cids
