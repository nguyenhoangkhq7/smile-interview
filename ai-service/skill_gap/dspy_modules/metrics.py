"""Evaluation metrics for all 5 Stage 1 (skill_gap) DSPy Modules."""

import json
from typing import Any, Callable, Dict, List, Optional

from skill_gap.domain.models import UNASSIGNED_JOB_ID

SUPERVISED_LEVELS = {"Intern", "Junior"}
AUTONOMOUS_LEVELS = {"Mid", "Senior", "Lead"}


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if hasattr(obj, key):
        return getattr(obj, key)
    if isinstance(obj, dict):
        return obj.get(key, default)
    return default


def _enum_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val.value) if hasattr(val, "value") else str(val).strip()


def _date_similarity(gold_date: Optional[str], pred_date: Optional[str]) -> float:
    if gold_date is None and pred_date is None:
        return 1.0
    if gold_date is None or pred_date is None:
        return 0.0
    g, p = str(gold_date).strip(), str(pred_date).strip()
    if g == p:
        return 1.0
    return 0.5 if len(g) >= 4 and len(p) >= 4 and g[:4] == p[:4] else 0.0


def _seniority_similarity(gold_sen: str, pred_sen: str) -> float:
    if not gold_sen or not pred_sen:
        return 0.0
    if gold_sen == pred_sen:
        return 1.0
    if (gold_sen in SUPERVISED_LEVELS and pred_sen in SUPERVISED_LEVELS) or (
        gold_sen in AUTONOMOUS_LEVELS and pred_sen in AUTONOMOUS_LEVELS
    ):
        return 0.6
    return 0.0


def job_extraction_metric(example: Any, pred: Any, trace: Any = None) -> float:
    gold_blocks = _get(example, "job_blocks", [])
    pred_blocks = _get(pred, "job_blocks", None)
    if pred_blocks is None or not isinstance(pred_blocks, list):
        return 0.0
    if not gold_blocks:
        return 1.0 if not pred_blocks else 0.0
    if not pred_blocks:
        return 0.0

    count_score = min(len(pred_blocks), len(gold_blocks)) / max(len(pred_blocks), len(gold_blocks))
    used = set()
    timeline_scores: List[float] = []
    seniority_scores: List[float] = []
    for g in gold_blocks:
        best_idx, best_t, best_s = None, -1.0, 0.0
        for idx, p in enumerate(pred_blocks):
            if idx in used:
                continue
            t = 0.5 * _date_similarity(_get(g, "start_date"), _get(p, "start_date")) + 0.5 * _date_similarity(
                _get(g, "end_date"), _get(p, "end_date")
            )
            s = _seniority_similarity(_enum_str(_get(g, "seniority_level")), _enum_str(_get(p, "seniority_level")))
            if t + s > best_t + best_s:
                best_idx, best_t, best_s = idx, t, s
        if best_idx is not None:
            used.add(best_idx)
            timeline_scores.append(best_t)
            seniority_scores.append(best_s)
        else:
            timeline_scores.append(0.0)
            seniority_scores.append(0.0)
    return round(
        0.25 * count_score
        + 0.45 * (sum(timeline_scores) / len(gold_blocks))
        + 0.30 * (sum(seniority_scores) / len(gold_blocks)),
        4,
    )


def span_mapping_metric(example: Any, pred: Any, trace: Any = None) -> float:
    gold_maps = _get(example, "span_mappings", [])
    pred_maps = _get(pred, "span_mappings", None)
    if pred_maps is None or not isinstance(pred_maps, list) or not gold_maps:
        return 0.0
    pred_by_span = {_get(p, "span", "").strip(): _get(p, "job_id", "") for p in pred_maps}
    exact = 0
    unassigned_tp = unassigned_fp = unassigned_fn = 0
    for g in gold_maps:
        span = _get(g, "span", "").strip()
        g_id = _get(g, "job_id", "")
        p_id = pred_by_span.get(span)
        if p_id == g_id:
            exact += 1
        if g_id == UNASSIGNED_JOB_ID and p_id == UNASSIGNED_JOB_ID:
            unassigned_tp += 1
        elif g_id != UNASSIGNED_JOB_ID and p_id == UNASSIGNED_JOB_ID:
            unassigned_fp += 1
        elif g_id == UNASSIGNED_JOB_ID and p_id != UNASSIGNED_JOB_ID:
            unassigned_fn += 1
    acc = exact / len(gold_maps)
    denom = 2 * unassigned_tp + unassigned_fp + unassigned_fn
    f1 = (2 * unassigned_tp / denom) if denom else 1.0
    return round(0.7 * acc + 0.3 * f1, 4)


def jd_auditor_metric(example: Any, pred: Any, trace: Any = None) -> float:
    gold = _get(example, "result")
    out = _get(pred, "result")
    if gold is None or out is None:
        return 0.0
    gold_blocks = {b.start: b for b in _get(gold, "blocks", [])}
    pred_blocks = {_get(b, "start"): b for b in _get(out, "blocks", [])}
    block_hits = 0.0
    for start, gb in gold_blocks.items():
        pb = pred_blocks.get(start)
        if pb is None:
            continue
        score = 0.5 if _get(pb, "kind") == gb.kind else 0.0
        if _get(pb, "skill_id") == gb.skill_id:
            score += 0.25
        if list(_get(pb, "outcomes", [])) == list(gb.outcomes):
            score += 0.25
        block_hits += score
    block_score = block_hits / max(1, len(gold_blocks))

    gold_levels = {s.jd_skill_id: float(s.required_level) for s in _get(gold, "skill_levels", [])}
    pred_levels = {_get(s, "jd_skill_id"): float(_get(s, "required_level", 3.0)) for s in _get(out, "skill_levels", [])}
    if gold_levels:
        level_score = sum(
            max(0.0, 1.0 - abs(gl - pred_levels[sid]) / 2.0) if sid in pred_levels else 0.0
            for sid, gl in gold_levels.items()
        ) / len(gold_levels)
    else:
        level_score = 1.0
    return round(0.65 * block_score + 0.35 * level_score, 4)


def span_richness_metric(example: Any, pred: Any, trace: Any = None) -> float:
    gold_items = _get(example, "analyses", [])
    pred_items = _get(pred, "analyses", None)
    if not gold_items or not isinstance(pred_items, list):
        return 0.0
    pred_map = {_get(p, "span", "").strip(): _enum_str(_get(p, "richness_label")) for p in pred_items}
    score = 0.0
    for g in gold_items:
        gold_label = _enum_str(_get(g, "richness_label"))
        pred_label = pred_map.get(_get(g, "span", "").strip())
        if pred_label == gold_label:
            score += 1.0
        elif {gold_label, pred_label} == {"LIST_ONLY", "AMBIGUOUS"}:
            score += 0.5
    return round(score / len(gold_items), 4)


def task_evidence_metric(example: Any, pred: Any, trace: Any = None) -> float:
    gold = _get(example, "result")
    out = _get(pred, "result")
    if gold is None or out is None:
        return 0.0
    ctx = json.loads(_get(example, "context", "{}"))
    valid_passages = {int(k) for k in ctx.get("cv_passages", {}).keys()}
    gold_tasks = {t.task_id: t for t in _get(gold, "tasks", [])}
    pred_tasks = {_get(t, "task_id"): t for t in _get(out, "tasks", [])}
    if not gold_tasks:
        return 1.0
    total = 0.0
    for tid, gt in gold_tasks.items():
        pt = pred_tasks.get(tid)
        if pt is None:
            continue
        p_ev = _get(pt, "evidence", [])
        if any(_get(item, "passage_id") not in valid_passages for item in p_ev):
            continue
        gold_demo = {item.passage_id for item in gt.evidence if item.kind == "DEMONSTRATED"}
        pred_demo = {_get(item, "passage_id") for item in p_ev if _get(item, "kind") == "DEMONSTRATED"}
        demo_match = 1.0 if gold_demo == pred_demo else 0.0
        gap_match = 1.0 if bool(gt.needs_verification) == bool(_get(pt, "needs_verification", [])) else 0.0
        total += 0.6 * demo_match + 0.4 * gap_match
    return round(total / len(gold_tasks), 4)


def evaluate_dspy_dataset(
    module: Any,
    dataset: List[Any],
    metric_fn: Callable[[Any, Any, Any], float],
) -> Dict[str, Any]:
    if not dataset:
        return {"mean_score": 0.0, "n_examples": 0, "scores": []}
    scores: List[float] = []
    for ex in dataset:
        try:
            pred = module(**ex.inputs())
            scores.append(float(metric_fn(ex, pred, None)))
        except Exception:
            scores.append(0.0)
    return {
        "mean_score": round(sum(scores) / len(scores), 4),
        "n_examples": len(scores),
        "scores": scores,
    }
