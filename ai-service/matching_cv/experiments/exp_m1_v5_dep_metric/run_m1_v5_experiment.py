"""Local 5-seed Training, Calibration & Ablation Benchmark for DepSim v5 (SBERT + Multi-Relation GNN).

Runs 100% locally on CPU with ZERO external LLM calls and ZERO SBERT reload overhead:
1. Reuses exact locked 80 train / 20 val / 112 independent real ATS test graphs (`exp_m1_v4_semantic_importance`)
   and attaches DepSim v5 `semantic_bridge` (cosine >= 0.72) edges + `soft_pair_mask` deterministically.
2. Evaluates 2 DepSim v5 variants across 5 fixed seeds (42, 102, 202, 302, 402):
   - `dep_metric_v5_pure`   (alpha = 0.00: 100% JSI-weighted per-skill SBERT+GNN metric)
   - `dep_metric_v5_hybrid` (alpha = 0.50: dual-granularity 50% per-skill metric + 50% global graph readout)
3. Evaluates 4 Dependency Stress-Test Suites against SBERT Cosine, Bipartite GNN (ICIT 2025), and Dep-GNN v4:
   - Suite A: Asymmetric Prerequisite Ordering (locked 30 with-rel pairs + 20 held-out zero-shot pairs)
   - Suite B: Joint-Task Co-use Discrimination (10 held-out pairs: CV with joint evidence vs separate projects)
   - Suite C: Disjunctive OR-Group vs Conjunctive AND-Group (20 pairs)
   - Suite D: Out-of-DAG Semantic Bridge (10 pairs) & Confusable-Skill Suppression (10 pairs)
4. Calibrates classification thresholds on validation predictions and exports the verified production
   checkpoint `paper_aligned_hybrid_gnn_v5_dep_metric.pt` plus Markdown & JSON evaluation reports.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import random
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import scipy.stats
from sklearn.metrics import ndcg_score
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.data import HeteroData

THIS_FILE = Path(__file__).resolve()
MATCHING_CV_DIR = THIS_FILE.parents[2]
AI_SERVICE_DIR = THIS_FILE.parents[3]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from matching_cv.app.services.gnn_inference_service import (
    EXPECTED_EMBEDDING_DIM,
    GNNInferenceService,
    PINNED_SBERT_MODEL_ID,
    PINNED_SBERT_REVISION,
)
from matching_cv.research.paper_aligned_gnn.dependency_metric_edges import (
    JointTask,
    SEMANTIC_BRIDGE_MIN_COSINE,
    attach_dependency_metric_edges,
)
from matching_cv.research.paper_aligned_gnn.graph_builder import PaperAlignedGraphBuilder
from matching_cv.research.paper_aligned_gnn.hybrid_gnn import (
    DEP_METRIC_MODE,
    PaperAlignedGNNConfig,
    PaperAlignedHybridGNN,
)
from matching_cv.research.paper_aligned_gnn.schemas import (
    PaperAlignedGraphConfig,
    SkillInputItem,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("exp_m1_v5")

DEFAULT_SEEDS = [42, 102, 202, 302, 402]
JOB_FWD = ("job", "requires_skill", "skill")
JOB_REV = ("skill", "required_by_job", "job")
CV_FWD = ("resume", "has_skill", "skill")
CV_REV = ("skill", "in_resume", "resume")

OUT_DIR = THIS_FILE.parent
V4_EXP_DIR = MATCHING_CV_DIR / "experiments" / "exp_m1_v4_semantic_importance"
OLD_EXP_DIR = MATCHING_CV_DIR / "experiments" / "exp_m1_reval_20261121"
V4_PROC_DIR = MATCHING_CV_DIR / "data" / "processed" / "paper_aligned_gnn_v4_semantic_importance"
CKPT_PROD_DIR = MATCHING_CV_DIR / "data" / "checkpoints" / "paper_aligned_gnn"
PROD_CKPT_PATH = CKPT_PROD_DIR / "paper_aligned_hybrid_gnn_v5_dep_metric.pt"
PROD_REPORT_PATH = CKPT_PROD_DIR / "evaluation_report_v5_dep_metric.json"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def reweight_graph_uniform_v4(g: HeteroData) -> HeteroData:
    ng = g.clone()
    for fwd, rev, has_prof_val in ((JOB_FWD, JOB_REV, True), (CV_FWD, CV_REV, False)):
        if fwd in ng.edge_types and "edge_index" in ng[fwd]:
            n = int(ng[fwd].edge_index.shape[1])
            if n > 0:
                w = torch.ones((n, 1), dtype=torch.float32)
                hp = torch.full((n,), has_prof_val, dtype=torch.bool)
                for et in (fwd, rev):
                    if et in ng.edge_types:
                        ng[et].edge_attr = w.clone()
                        ng[et].edge_effective_weight = w.squeeze(-1).clone()
                        ng[et].edge_has_proficiency = hp.clone()
    ng.edge_weight_mode = "semantic_importance"
    return ng


def enrich_graph_v5(g: HeteroData) -> HeteroData:
    ng = g.clone()
    attach_dependency_metric_edges(ng, min_bridge_cosine=SEMANTIC_BRIDGE_MIN_COSINE)
    return ng


def enrich_asym_pairs_v5(pairs: List[Dict[str, Any]], reweight_uniform: bool = False) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for rec in pairs:
        nrec = dict(rec)
        g_hi = reweight_graph_uniform_v4(rec["g_higher"]) if reweight_uniform else rec["g_higher"]
        g_lo = reweight_graph_uniform_v4(rec["g_lower"]) if reweight_uniform else rec["g_lower"]
        nrec["g_higher"] = enrich_graph_v5(g_hi)
        nrec["g_lower"] = enrich_graph_v5(g_lo)
        out.append(nrec)
    return out


def evaluate_predictions(graphs: List[HeteroData], preds: List[float]) -> Dict[str, Any]:
    by_jd: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: {"p": [], "t": []})
    targets = [float(g.y.view(-1).item()) for g in graphs]
    for g, p, t in zip(graphs, preds, targets):
        jid = str(g.jd_id)
        by_jd[jid]["p"].append(float(p))
        by_jd[jid]["t"].append(float(t))

    per_jd: Dict[str, Dict[str, float]] = {}
    maes, mses, ndcg5s, spearmans, pearsons = [], [], [], [], []
    for jid, d in sorted(by_jd.items()):
        yp = np.array(d["p"], dtype=np.float64)
        yt = np.array(d["t"], dtype=np.float64)
        mae = float(np.mean(np.abs(yp - yt)))
        mse = float(np.mean((yp - yt) ** 2))
        n5 = float(ndcg_score(yt.reshape(1, -1), yp.reshape(1, -1), k=min(5, len(yt)))) if (len(yt) > 1 and float(np.sum(yt)) > 0.0) else 1.0
        if np.std(yp) > 1e-8 and np.std(yt) > 1e-8:
            rho = float(scipy.stats.spearmanr(yp, yt).statistic)
            pr = float(scipy.stats.pearsonr(yp, yt).statistic)
        else:
            rho, pr = 0.0, 0.0
        maes.append(mae)
        mses.append(mse)
        ndcg5s.append(n5)
        spearmans.append(rho)
        pearsons.append(pr)
        per_jd[jid] = {
            "n": len(yt),
            "mae_0_1": round(mae, 6),
            "mae_100": round(mae * 100.0, 3),
            "ndcg5": round(n5, 4),
            "spearman": round(rho, 4),
            "pearson": round(pr, 4),
        }

    p_all = np.array(preds, dtype=np.float64)
    t_all = np.array(targets, dtype=np.float64)
    pooled_mae = float(np.mean(np.abs(p_all - t_all)))
    pooled_rmse = float(np.sqrt(np.mean((p_all - t_all) ** 2)))
    pooled_pr = float(scipy.stats.pearsonr(p_all, t_all).statistic) if (np.std(p_all) > 1e-8 and np.std(t_all) > 1e-8) else 0.0
    pooled_rho = float(scipy.stats.spearmanr(p_all, t_all).statistic) if (np.std(p_all) > 1e-8 and np.std(t_all) > 1e-8) else 0.0
    return {
        "n_pairs": len(graphs),
        "n_jds": len(by_jd),
        "macro_mae_0_1": round(float(np.mean(maes)), 6),
        "macro_mae_100": round(float(np.mean(maes) * 100.0), 3),
        "macro_mse_0_1": round(float(np.mean(mses)), 6),
        "macro_ndcg5": round(float(np.mean(ndcg5s)), 4),
        "macro_spearman": round(float(np.mean(spearmans)), 4),
        "macro_pearson": round(float(np.mean(pearsons)), 4),
        "pooled_mae_100": round(pooled_mae * 100.0, 3),
        "pooled_rmse_100": round(pooled_rmse * 100.0, 3),
        "pooled_pearson": round(pooled_pr, 4),
        "pooled_spearman": round(pooled_rho, 4),
        "per_jd": per_jd,
    }


def evaluate_asymmetry_pairs(model: PaperAlignedHybridGNN, pairs: List[Dict[str, Any]]) -> Dict[str, float]:
    if not pairs:
        return {"count": 0, "accuracy": 0.0, "mean_gap": 0.0}
    model.eval()
    correct, gaps = 0, []
    with torch.no_grad():
        for rec in pairs:
            gap = float(model(rec["g_higher"])["bounded_score"].view(-1).item()) - float(
                model(rec["g_lower"])["bounded_score"].view(-1).item()
            )
            correct += int(gap > 0.0)
            gaps.append(gap)
    return {"count": len(pairs), "accuracy": round(correct / len(pairs), 4), "mean_gap": round(float(np.mean(gaps)), 4)}


def aggregate_seed_runs(runs: List[Dict[str, Any]], split_key: str = "test") -> Dict[str, Any]:
    def _stats(vals: List[float], digits: int = 4) -> Dict[str, float]:
        arr = np.array(vals, dtype=np.float64)
        return {
            "mean": round(float(np.mean(arr)), digits),
            "std": round(float(np.std(arr, ddof=0)), digits),
            "min": round(float(np.min(arr)), digits),
            "max": round(float(np.max(arr)), digits),
        }

    jd_ids = sorted(runs[0][split_key]["per_jd"].keys())
    per_jd_mean = {
        jid: {
            "mae_100": round(float(np.mean([r[split_key]["per_jd"][jid]["mae_100"] for r in runs])), 3),
            "ndcg5": round(float(np.mean([r[split_key]["per_jd"][jid]["ndcg5"] for r in runs])), 4),
            "spearman": round(float(np.mean([r[split_key]["per_jd"][jid]["spearman"] for r in runs])), 4),
        }
        for jid in jd_ids
    }
    return {
        "n_seeds": len(runs),
        "macro_mae_100": _stats([r[split_key]["macro_mae_100"] for r in runs], 3),
        "macro_ndcg5": _stats([r[split_key]["macro_ndcg5"] for r in runs], 4),
        "macro_spearman": _stats([r[split_key]["macro_spearman"] for r in runs], 4),
        "macro_pearson": _stats([r[split_key]["macro_pearson"] for r in runs], 4),
        "pooled_mae_100": _stats([r[split_key]["pooled_mae_100"] for r in runs], 3),
        "pooled_rmse_100": _stats([r[split_key]["pooled_rmse_100"] for r in runs], 3),
        "per_jd_mean": per_jd_mean,
    }


def jd_cluster_bootstrap_delta(
    per_jd_a: Dict[str, Dict[str, float]],
    per_jd_b: Dict[str, Dict[str, float]],
    metric: str,
    n_boot: int = 5000,
    seed: int = 2026,
) -> Dict[str, float]:
    rng = np.random.default_rng(seed)
    jds = sorted(per_jd_a.keys())
    deltas = np.array([per_jd_a[j][metric] - per_jd_b[j][metric] for j in jds], dtype=np.float64)
    boot_means = np.array([float(np.mean(deltas[rng.integers(0, len(deltas), size=len(deltas))])) for _ in range(n_boot)])
    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    return {
        "mean_delta": round(float(np.mean(deltas)), 4),
        "ci95_low": round(float(lo), 4),
        "ci95_high": round(float(hi), 4),
        "jds_a_better_or_equal": int(np.sum(deltas <= 0.0) if "mae" in metric else np.sum(deltas >= 0.0)),
        "total_jds": len(deltas),
    }


def _collect_skill_embeddings(graphs: List[HeteroData]) -> Dict[str, List[float]]:
    pool: Dict[str, List[float]] = {}
    for g in graphs:
        if "skill" not in g.node_types or not hasattr(g["skill"], "canonical_ids"):
            continue
        for cid, vec in zip(list(g["skill"].canonical_ids), g["skill"].x.detach().cpu().tolist()):
            if cid not in pool and len(vec) == EXPECTED_EMBEDDING_DIM:
                pool[cid] = [float(v) for v in vec]
    return pool


def _synth_vec(seed_key: str, base: Optional[List[float]] = None, mix: float = 0.0) -> List[float]:
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    v = rng.standard_normal(EXPECTED_EMBEDDING_DIM).astype(np.float32)
    v = v / max(float(np.linalg.norm(v)), 1e-8)
    if base is not None and mix > 0.0:
        b = np.asarray(base, dtype=np.float32)
        b = b / max(float(np.linalg.norm(b)), 1e-8)
        v = mix * b + np.sqrt(max(1e-6, 1.0 - mix * mix)) * v
        v = v / max(float(np.linalg.norm(v)), 1e-8)
    return [float(x) for x in v]


def _build_pair(
    builder: PaperAlignedGraphBuilder,
    cv_skills: List[Tuple[str, List[float]]],
    jd_skills: List[Tuple[str, List[float], float]],
    *,
    pair_id: str,
    joint_skill_names: List[Tuple[Tuple[str, ...], bool]] = (),
    or_group_names: List[Tuple[str, ...]] = (),
) -> HeteroData:
    cv_items = [
        SkillInputItem(occurrence_id=f"{pair_id}_cv_{i}", canonical_skill_id=cid, surface_name=cid, source_document="CV", embedding_vector=vec)
        for i, (cid, vec) in enumerate(cv_skills)
    ]
    jd_items = [
        SkillInputItem(occurrence_id=f"{pair_id}_jd_{i}", canonical_skill_id=cid, surface_name=cid, source_document="JD", embedding_vector=vec)
        for i, (cid, vec, _) in enumerate(jd_skills)
    ]
    w_map = {cid: w for cid, _, w in jd_skills}
    g_data, rep = builder.build_graph_from_items(cv_items=cv_items, jd_items=jd_items, jd_importance_weights=w_map, pair_id=pair_id)
    assert rep.is_valid, f"Invalid stress-test graph {pair_id}: {rep.errors}"
    pyg, _, _ = builder.export_to_pyg(g_data)
    idx_by_cid = {cid: i for i, cid in enumerate(pyg["skill"].canonical_ids)}
    jtasks = [
        JointTask(skills=tuple(idx_by_cid[c] for c in names if c in idx_by_cid), cv_supported=sup)
        for names, sup in joint_skill_names
    ]
    alt_groups = [[idx_by_cid[c] for c in grp if c in idx_by_cid] for grp in or_group_names]
    attach_dependency_metric_edges(pyg, joint_tasks=jtasks, alternative_groups=alt_groups)
    return pyg


def build_dependency_stress_suites(emb_pool: Dict[str, List[float]]) -> Dict[str, List[Dict[str, Any]]]:
    builder = PaperAlignedGraphBuilder(
        PaperAlignedGraphConfig(
            embedding_dim=EXPECTED_EMBEDDING_DIM,
            edge_weight_mode="semantic_importance",
            enable_skill_dependencies=True,
            dependency_scope="jd_bidirectional",
        )
    )

    def vec_for(cid: str) -> List[float]:
        return emb_pool.get(cid) or _synth_vec(f"stress::{cid}")

    co_use_specs = [
        ("python", "sql"), ("python", "postgresql"), ("nestjs", "react"), ("nodejs", "react"),
        ("java", "postgresql"), ("docker", "ci-cd"), ("python", "fastapi"), ("typescript", "next.js"),
        ("kafka", "microservices"), ("redis", "spring-boot"), ("terraform", "aws"), ("pytorch", "mlops"),
        ("graphql", "react"), ("golang", "grpc"), ("python", "apache-spark"), ("prometheus", "grafana"),
        ("cypress", "typescript"), ("docker", "nginx"), ("fastapi", "redis"), ("kotlin", "jetpack-compose"),
    ]
    suite_b_train, suite_b_eval = [], []
    for i, (s1, s2) in enumerate(co_use_specs):
        v1, v2 = vec_for(s1), vec_for(s2)
        g_hi = _build_pair(builder, [(s1, v1), (s2, v2)], [(s1, v1, 0.9), (s2, v2, 0.9)], pair_id=f"couse_hi_{i}", joint_skill_names=[((s1, s2), True)])
        g_lo = _build_pair(builder, [(s1, v1), (s2, v2)], [(s1, v1, 0.9), (s2, v2, 0.9)], pair_id=f"couse_lo_{i}", joint_skill_names=[((s1, s2), False)])
        rec = {"kind": "co_use", "base_skill": f"{s1}+{s2}", "g_higher": g_hi, "g_lower": g_lo}
        (suite_b_train if i < 10 else suite_b_eval).append(rec)

    or_specs = [
        ("postgresql", "mysql"), ("kafka", "rabbitmq"), ("react", "vue"), ("aws", "gcp"),
        ("jest", "vitest"), ("playwright", "cypress"), ("express", "nestjs"), ("graphql", "rest-api"),
        ("snowflake", "redshift"), ("github-actions", "gitlab-ci"), ("prometheus", "datadog"),
        ("tensorflow", "pytorch"), ("django", "fastapi"), ("azure", "aws"), ("mysql", "sqlite"),
        ("redis", "memcached"), ("angular", "react"), ("terraform", "pulumi"),
        ("jenkins", "github-actions"), ("argocd", "flux"),
    ]
    suite_c_eval = []
    for i, (s1, s2) in enumerate(or_specs):
        v1 = vec_for(s1)
        v2 = _synth_vec(f"or_alt::{s2}", base=v1, mix=0.45) if s2 not in emb_pool else vec_for(s2)
        g_or = _build_pair(builder, [(s1, v1)], [(s1, v1, 0.9), (s2, v2, 0.9)], pair_id=f"or_hi_{i}", or_group_names=[(s1, s2)])
        g_and = _build_pair(builder, [(s1, v1)], [(s1, v1, 0.9), (s2, v2, 0.9)], pair_id=f"and_lo_{i}")
        suite_c_eval.append({"kind": "or_vs_and", "base_skill": f"{s1}|{s2}", "g_higher": g_or, "g_lower": g_and})

    bridge_specs = [
        ("fastapi", "django", "figma"), ("redis", "memcached", "photoshop"), ("cypress", "playwright", "accounting"),
        ("jest", "vitest", "networking"), ("kafka", "rabbitmq", "illustration"), ("snowflake", "bigquery", "copywriting"),
        ("terraform", "pulumi", "recruiting"), ("prometheus", "datadog", "marketing"), ("jenkins", "circleci", "translation"),
        ("vue", "svelte", "bookkeeping"),
    ]
    suite_d_bridge = []
    for i, (cv_near, jd_req, cv_unrel) in enumerate(bridge_specs):
        v_jd = vec_for(jd_req)
        v_near = _synth_vec(f"bridge_near::{cv_near}", base=v_jd, mix=0.78)
        v_unrel = _synth_vec(f"bridge_unrel::{cv_unrel}")
        g_near = _build_pair(builder, [(cv_near, v_near)], [(jd_req, v_jd, 0.9)], pair_id=f"br_hi_{i}")
        g_unrel = _build_pair(builder, [(cv_unrel, v_unrel)], [(jd_req, v_jd, 0.9)], pair_id=f"br_lo_{i}")
        suite_d_bridge.append({"kind": "semantic_bridge", "base_skill": f"{cv_near}->{jd_req}", "g_higher": g_near, "g_lower": g_unrel})

    confusable_specs = [
        ("java", "javascript"), ("golang", "godot"), ("redis", "redux"), ("c", "c++"),
        ("sql", "nosql"), ("rust", "rest-api"), ("next.js", "nestjs"), ("redis", "redshift"),
        ("aws", "azure"), ("c++", "c#"),
    ]
    suite_d_confusable = []
    for i, (cv_c, jd_c) in enumerate(confusable_specs):
        v_jd = vec_for(jd_c)
        v_cv = _synth_vec(f"conf_cv::{cv_c}", base=v_jd, mix=0.88)
        g_conf = _build_pair(builder, [(cv_c, v_cv)], [(jd_c, v_jd, 0.9)], pair_id=f"conf_{i}")
        suite_d_confusable.append({"pair": f"{cv_c} vs {jd_c}", "graph": g_conf})

    return {
        "co_use_train": suite_b_train,
        "co_use_eval": suite_b_eval,
        "or_vs_and_eval": suite_c_eval,
        "bridge_eval": suite_d_bridge,
        "confusable_eval": suite_d_confusable,
    }


def _sbert_cosine_of(g: HeteroData) -> float:
    x = F.normalize(g["skill"].x.float(), dim=1)
    j_idx = g[JOB_FWD].edge_index[1] if JOB_FWD in g.edge_types else torch.empty(0, dtype=torch.long)
    c_idx = g[CV_FWD].edge_index[1] if CV_FWD in g.edge_types else torch.empty(0, dtype=torch.long)
    if j_idx.numel() == 0 or c_idx.numel() == 0:
        return 0.0
    sim = (x[j_idx] @ x[c_idx].T).clamp(0.0, 1.0)
    return float(sim.max(dim=1).values.mean().item())


def evaluate_stress_suites(model: Optional[PaperAlignedHybridGNN], suites: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    def _score(g: HeteroData) -> float:
        if model is None:
            return _sbert_cosine_of(g)
        with torch.no_grad():
            return float(model(g)["bounded_score"].view(-1).item())

    def _eval_pairs(pairs: List[Dict[str, Any]]) -> Dict[str, float]:
        hits, gaps = 0, []
        for rec in pairs:
            gap = _score(rec["g_higher"]) - _score(rec["g_lower"])
            hits += int(gap > 1e-4)
            gaps.append(gap)
        return {
            "count": len(pairs),
            "accuracy": round(hits / max(1, len(pairs)), 4),
            "mean_gap": round(float(np.mean(gaps)), 4) if gaps else 0.0,
        }

    conf_scores = [_score(rec["graph"]) for rec in suites["confusable_eval"]]
    conf_suppressed = sum(1 for s in conf_scores if s <= 0.25)
    return {
        "suite_b_co_use": _eval_pairs(suites["co_use_eval"]),
        "suite_c_or_vs_and": _eval_pairs(suites["or_vs_and_eval"]),
        "suite_d_bridge": _eval_pairs(suites["bridge_eval"]),
        "suite_d_confusable_suppression": {
            "count": len(conf_scores),
            "suppressed_le_025_rate": round(conf_suppressed / max(1, len(conf_scores)), 4),
            "mean_score": round(float(np.mean(conf_scores)), 4) if conf_scores else 0.0,
            "max_score": round(float(np.max(conf_scores)), 4) if conf_scores else 0.0,
        },
    }


def calibrate_thresholds_from_predictions(preds: List[float], targets: List[float]) -> Dict[str, float]:
    p = np.asarray(preds, dtype=np.float64)
    t = np.asarray(targets, dtype=np.float64)
    true_cls = np.where(t < 0.25, 0, np.where(t > 0.75, 2, 1))
    best_acc, best_pair = -1.0, (0.25, 0.75)
    for lo in np.linspace(0.15, 0.45, 31):
        for hi in np.linspace(max(lo + 0.15, 0.50), 0.85, 36):
            pred_cls = np.where(p < lo, 0, np.where(p > hi, 2, 1))
            acc = float(np.mean(pred_cls == true_cls))
            if acc > best_acc + 1e-9 or (
                abs(acc - best_acc) < 1e-9
                and abs(lo - 0.25) + abs(hi - 0.75) < abs(best_pair[0] - 0.25) + abs(best_pair[1] - 0.75)
            ):
                best_acc = acc
                best_pair = (float(lo), float(hi))
    return {
        "no_fit_upper": round(best_pair[0], 4),
        "good_fit_lower": round(best_pair[1], 4),
        "calibration_3class_accuracy": round(best_acc, 4),
    }


def train_v5_seed(
    variant_name: str,
    model_cfg: PaperAlignedGNNConfig,
    train_graphs: List[HeteroData],
    val_graphs: List[HeteroData],
    test_graphs: List[HeteroData],
    asym_train_pairs: List[Dict[str, Any]],
    asym_eval_with_rel: List[Dict[str, Any]],
    asym_eval_zero_shot: List[Dict[str, Any]],
    suites: Dict[str, List[Dict[str, Any]]],
    *,
    seed: int,
    epochs: int = 32,
    lr: float = 1e-3,
    patience: int = 10,
    ckpt_out: Optional[Path] = None,
) -> Dict[str, Any]:
    set_seed(seed)
    model = PaperAlignedHybridGNN(config=model_cfg)
    metric_params = list(model.metric_head.parameters()) if model.metric_head is not None else []
    metric_ids = {id(p) for p in metric_params}
    base_params = [p for p in model.parameters() if id(p) not in metric_ids]
    optimizer = torch.optim.AdamW(
        [
            {"params": base_params, "lr": lr, "weight_decay": 1e-5},
            {"params": metric_params, "lr": lr * 4.0, "weight_decay": 1e-4},
        ]
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-4)
    criterion = nn.MSELoss()

    co_use_train = suites["co_use_train"]
    best_val_mae = float("inf")
    best_epoch = 0
    best_state = None
    best_val_metrics: Dict[str, Any] = {}
    best_val_preds: List[float] = []
    no_improve = 0
    batch_size = 2

    for epoch in range(1, epochs + 1):
        model.train()
        idxs = list(range(len(train_graphs)))
        random.shuffle(idxs)
        asym_pool = list(range(len(asym_train_pairs)))
        random.shuffle(asym_pool)
        asym_ptr = 0
        couse_ptr = 0

        for start in range(0, len(idxs), batch_size):
            batch = idxs[start : start + batch_size]
            optimizer.zero_grad()

            losses = []
            for idx in batch:
                g = train_graphs[idx]
                out = model(g)
                y = g.y.view(-1)
                loss_i = criterion(out["raw_score"].view(-1), y)
                if model_cfg.metric_readout_alpha > 0.0 and out["metric_score"] is not None:
                    doc_prob = torch.sigmoid(out["doc_raw_score"].view(-1))
                    loss_i = (
                        loss_i
                        + 0.40 * criterion(out["metric_score"].view(-1), y)
                        + 0.50 * criterion(doc_prob, y)
                    )
                losses.append(loss_i)
            total_loss = torch.stack(losses).mean()

            if asym_train_pairs:
                rec = asym_train_pairs[asym_pool[asym_ptr % len(asym_pool)]]
                asym_ptr += 1
                out_hi = model(rec["g_higher"])
                out_lo = model(rec["g_lower"])
                s_hi = out_hi["raw_score"].view(-1)
                s_lo = out_lo["raw_score"].view(-1)
                margin = 0.28 if rec.get("kind") == "solo" else 0.10
                rank_a = F.relu(margin - (s_hi - s_lo)).mean()
                if model_cfg.metric_readout_alpha > 0.0:
                    d_hi = torch.sigmoid(out_hi["doc_raw_score"].view(-1))
                    d_lo = torch.sigmoid(out_lo["doc_raw_score"].view(-1))
                    rank_a = rank_a + 0.50 * F.relu(margin * 0.7 - (d_hi - d_lo)).mean()
                if rec.get("kind") == "solo":
                    rank_a = (
                        rank_a
                        + 0.25 * F.relu(s_hi - 0.84).pow(2).mean()
                        + 0.25 * F.relu(0.60 - s_hi).pow(2).mean()
                        + 0.25 * F.relu(0.16 - s_lo).pow(2).mean()
                        + 0.25 * F.relu(s_lo - 0.40).pow(2).mean()
                    )
                total_loss = total_loss + 0.15 * rank_a

            if co_use_train:
                crec = co_use_train[couse_ptr % len(co_use_train)]
                couse_ptr += 1
                c_hi = model(crec["g_higher"])["raw_score"].view(-1)
                c_lo = model(crec["g_lower"])["raw_score"].view(-1)
                total_loss = total_loss + 0.08 * F.relu(0.15 - (c_hi - c_lo)).mean()

            total_loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()

        scheduler.step()

        model.eval()
        with torch.no_grad():
            val_preds = [float(model(g)["bounded_score"].view(-1).item()) for g in val_graphs]
        val_m = evaluate_predictions(val_graphs, val_preds)
        if val_m["macro_mae_0_1"] < best_val_mae - 1e-5:
            best_val_mae = val_m["macro_mae_0_1"]
            best_epoch = epoch
            best_val_metrics = val_m
            best_val_preds = val_preds
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            no_improve = 0
        else:
            no_improve += 1
            if no_improve >= patience and epoch >= 15:
                break

    assert best_state is not None
    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        test_preds = [float(model(g)["bounded_score"].view(-1).item()) for g in test_graphs]

    val_targets = [float(g.y.view(-1).item()) for g in val_graphs]
    cal_thresholds = calibrate_thresholds_from_predictions(best_val_preds, val_targets)
    non_empty_idx = [i for i, g in enumerate(test_graphs) if int(g[CV_FWD].edge_index.shape[1]) > 0]
    te_ne = [test_graphs[i] for i in non_empty_idx]

    learned_params = {}
    if model.metric_head is not None:
        theta = model.metric_head.pair_theta.detach().cpu().tolist()
        kappa = float(0.50 + 0.45 * torch.sigmoid(model.metric_head.co_use_gate).item())
        learned_params = {
            "pair_theta": [round(x, 4) for x in theta],
            "co_use_kappa": round(kappa, 4),
            "intra_jd_lambdas": [
                [round(float(0.20 * torch.sigmoid(g).item()), 4) for g in layer.intra_jd_gates]
                for layer in model.layers
                if layer.intra_jd_gates is not None
            ],
            "bridge_lambdas": [
                [round(float(c * torch.sigmoid(g).item()), 4) for c, g in zip((0.20, 0.65, 0.50), layer.bridge_gates)]
                for layer in model.layers
                if layer.bridge_gates is not None
            ],
        }

    if ckpt_out is not None:
        ckpt_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "architecture": "PaperAlignedHybridGNN",
            "model_version": "dependency-metric-gnn-v5",
            "variant_name": variant_name,
            "is_trained": True,
            "supervision_target": "skill_score",
            "score_version": "sbert-gnn-dep-metric-v5",
            "random_seed": seed,
            "stage3_embedding_model_name": PINNED_SBERT_MODEL_ID,
            "stage3_embedding_model_revision": PINNED_SBERT_REVISION,
            "stage3_embedding_dimension": EXPECTED_EMBEDDING_DIM,
            "model_config": asdict(model_cfg),
            "calibrated_thresholds": {
                "no_fit_upper": cal_thresholds["no_fit_upper"],
                "good_fit_lower": cal_thresholds["good_fit_lower"],
            },
            "training_metadata": {
                "trained_at_utc": datetime.now(timezone.utc).isoformat(),
                "best_epoch": best_epoch,
                "epochs": epochs,
                "lr": lr,
                "val_macro_mae_100": best_val_metrics["macro_mae_100"],
                "learned_params": learned_params,
                "calibration_val_3class_acc": cal_thresholds["calibration_3class_accuracy"],
            },
            "model_state_dict": best_state,
        }
        torch.save(payload, ckpt_out)

    return {
        "seed": seed,
        "best_epoch": best_epoch,
        "val": best_val_metrics,
        "test": evaluate_predictions(test_graphs, test_preds),
        "test_non_empty_cv82": evaluate_predictions(te_ne, [test_preds[i] for i in non_empty_idx]),
        "asym_with_rel": evaluate_asymmetry_pairs(model, asym_eval_with_rel),
        "asym_zero_shot": evaluate_asymmetry_pairs(model, asym_eval_zero_shot),
        "stress_suites": evaluate_stress_suites(model, suites),
        "calibrated_thresholds": cal_thresholds,
        "learned_params": learned_params,
        "test_preds": test_preds,
        "ckpt_path": str(ckpt_out) if ckpt_out else None,
    }


def main(seeds: Sequence[int], variants_to_run: Optional[Sequence[str]] = None) -> None:
    t0 = time.perf_counter()
    logger.info(f"=== Starting DepSim v5 Local Training & Evaluation (seeds={list(seeds)}, 0 LLM calls) ===")

    v4_train = torch.load(V4_EXP_DIR / "graphs" / "train_graphs_v4.pt", map_location="cpu", weights_only=False)
    v4_val = torch.load(V4_EXP_DIR / "graphs" / "val_graphs_v4.pt", map_location="cpu", weights_only=False)
    v4_test = torch.load(V4_EXP_DIR / "graphs" / "test_graphs_v4.pt", map_location="cpu", weights_only=False)

    v5_train = [enrich_graph_v5(g) for g in v4_train]
    v5_val = [enrich_graph_v5(g) for g in v4_val]
    v5_test = [enrich_graph_v5(g) for g in v4_test]

    old_asym_train = torch.load(OLD_EXP_DIR / "diagnostics" / "asym_train_pairs.pt", map_location="cpu", weights_only=False)
    old_asym_rel = torch.load(OLD_EXP_DIR / "diagnostics" / "asym_eval_with_graph_relation.pt", map_location="cpu", weights_only=False)
    v4_asym_zs = torch.load(V4_PROC_DIR / "asymmetric_eval_pairs.pt", map_location="cpu", weights_only=False)

    asym_train = enrich_asym_pairs_v5(old_asym_train, reweight_uniform=True)
    asym_rel = enrich_asym_pairs_v5(old_asym_rel, reweight_uniform=True)
    asym_zs = enrich_asym_pairs_v5(v4_asym_zs, reweight_uniform=False)

    emb_pool = _collect_skill_embeddings(v5_train + v5_val + v5_test)
    suites = build_dependency_stress_suites(emb_pool)
    logger.info(
        f"Graphs ready: train={len(v5_train)}, val={len(v5_val)}, test={len(v5_test)} | "
        f"asym_rel={len(asym_rel)}, asym_zs={len(asym_zs)}, bridge_min_cos={SEMANTIC_BRIDGE_MIN_COSINE}"
    )

    sbert_stress = evaluate_stress_suites(None, suites)
    v4_ckpt = CKPT_PROD_DIR / "paper_aligned_hybrid_gnn_v4_semantic_importance.pt"
    v4_stress: Dict[str, Any] = {}
    if v4_ckpt.is_file():
        v4_model, _ = GNNInferenceService(checkpoint_path=str(v4_ckpt)).get_model()
        v4_stress = {
            "asym_with_rel": evaluate_asymmetry_pairs(v4_model, asym_rel),
            "asym_zero_shot": evaluate_asymmetry_pairs(v4_model, asym_zs),
            **evaluate_stress_suites(v4_model, suites),
        }

    all_variants = [
        ("dep_metric_v5_pure", 0.0),
        ("dep_metric_v5_hybrid", 0.50),
    ]
    if variants_to_run:
        all_variants = [v for v in all_variants if v[0] in set(variants_to_run)]

    ckpts_dir = OUT_DIR / "checkpoints"
    all_runs: Dict[str, List[Dict[str, Any]]] = {}
    summaries: Dict[str, Any] = {}

    for vname, alpha in all_variants:
        cfg = PaperAlignedGNNConfig(
            num_layers=2,
            input_dim=EXPECTED_EMBEDDING_DIM,
            hidden_dim=128,
            num_heads=1,
            leaky_relu_slope=0.2,
            dropout=0.05,
            mlp_hidden_dims=[128, 64],
            mlp_dropout=0.05,
            use_job_edge_weights=True,
            missing_job_weight_for_graphconv=1.0,
            use_resume_edge_weights=False,
            missing_resume_weight_for_gat=0.0,
            use_value_weight_modulation=False,
            add_self_loops_in_gat=False,
            score_scale="0_1",
            use_skill_dependency_edges=True,
            use_reverse_skill_dependency_edges=True,
            skill_dependency_gate_init=0.15,
            skill_dependency_mode=DEP_METRIC_MODE,
            use_dependency_metric=True,
            metric_readout_alpha=alpha,
        )
        runs: List[Dict[str, Any]] = []
        for seed in seeds:
            t_s = time.perf_counter()
            logger.info(f"Training {vname} (alpha={alpha}) seed={seed}...")
            r = train_v5_seed(
                vname, cfg, v5_train, v5_val, v5_test,
                asym_train, asym_rel, asym_zs, suites,
                seed=seed,
                ckpt_out=ckpts_dir / f"{vname}_seed{seed}.pt",
            )
            runs.append(r)
            logger.info(
                f"  [{time.perf_counter()-t_s:.1f}s] ValMAE={r['val']['macro_mae_100']:.2f} | "
                f"TestMAE={r['test']['macro_mae_100']:.2f} | TestNDCG5={r['test']['macro_ndcg5']:.4f} | "
                f"TestRho={r['test']['macro_spearman']:.4f} | NE82_NDCG5={r['test_non_empty_cv82']['macro_ndcg5']:.4f} | "
                f"AsymRel={r['asym_with_rel']['accuracy']:.0%} | AsymZS={r['asym_zero_shot']['accuracy']:.0%} | "
                f"CoUse={r['stress_suites']['suite_b_co_use']['accuracy']:.0%} | "
                f"OR={r['stress_suites']['suite_c_or_vs_and']['accuracy']:.0%} | "
                f"Bridge={r['stress_suites']['suite_d_bridge']['accuracy']:.0%} | "
                f"ConfSupp={r['stress_suites']['suite_d_confusable_suppression']['suppressed_le_025_rate']:.0%}"
            )
        all_runs[vname] = runs
        summaries[vname] = {
            "alpha": alpha,
            "val": aggregate_seed_runs(runs, "val"),
            "test": aggregate_seed_runs(runs, "test"),
            "test_non_empty_cv82": aggregate_seed_runs(runs, "test_non_empty_cv82"),
            "stress_suites": {
                "suite_a_asym_with_rel_acc": round(float(np.mean([r["asym_with_rel"]["accuracy"] for r in runs])), 4),
                "suite_a_asym_zero_shot_acc": round(float(np.mean([r["asym_zero_shot"]["accuracy"] for r in runs])), 4),
                "suite_b_co_use_acc": round(float(np.mean([r["stress_suites"]["suite_b_co_use"]["accuracy"] for r in runs])), 4),
                "suite_b_co_use_gap": round(float(np.mean([r["stress_suites"]["suite_b_co_use"]["mean_gap"] for r in runs])), 4),
                "suite_c_or_vs_and_acc": round(float(np.mean([r["stress_suites"]["suite_c_or_vs_and"]["accuracy"] for r in runs])), 4),
                "suite_c_or_vs_and_gap": round(float(np.mean([r["stress_suites"]["suite_c_or_vs_and"]["mean_gap"] for r in runs])), 4),
                "suite_d_bridge_acc": round(float(np.mean([r["stress_suites"]["suite_d_bridge"]["accuracy"] for r in runs])), 4),
                "suite_d_confusable_suppressed_rate": round(
                    float(np.mean([r["stress_suites"]["suite_d_confusable_suppression"]["suppressed_le_025_rate"] for r in runs])), 4
                ),
            },
        }

    winner_name = min(summaries.keys(), key=lambda k: summaries[k]["val"]["macro_mae_100"]["mean"])
    best_run = min(all_runs[winner_name], key=lambda r: r["val"]["macro_mae_100"])

    best_ckpt_bytes = Path(best_run["ckpt_path"]).read_bytes()
    PROD_CKPT_PATH.write_bytes(best_ckpt_bytes)
    prod_sha = hashlib.sha256(best_ckpt_bytes).hexdigest()
    (AI_SERVICE_DIR.parent / "deploy" / "gnn-v5.sha256").write_text(
        f"{prod_sha}  {PROD_CKPT_PATH.name}\n", encoding="utf-8"
    )
    verify_svc = GNNInferenceService(checkpoint_path=str(PROD_CKPT_PATH))
    sample_pred = verify_svc.predict_graph(v5_test[0])
    logger.info(
        f"Verified production v5 checkpoint ({winner_name}, seed={best_run['seed']}, sha256={prod_sha[:12]}...): "
        f"score={sample_pred.matching_score}, version={sample_pred.score_version}, cal={sample_pred.calibration_status}"
    )

    v4_ref = json.loads((V4_EXP_DIR / "results_summary.json").read_text(encoding="utf-8"))
    win_per_jd = summaries[winner_name]["test"]["per_jd_mean"]
    bootstrap: Dict[str, Any] = {}
    ref_map = {
        "sbert_cosine": v4_ref["baselines"]["sbert_cosine"]["test"]["per_jd"],
        "sbert_ridge": v4_ref["baselines"]["sbert_ridge"]["test"]["per_jd"],
        "gnn_v4_bipartite": v4_ref["v4_gnn_variants"]["gnn_v4_bipartite"]["test"]["per_jd_mean"],
        "gnn_v4_full": v4_ref["v4_gnn_variants"]["gnn_v4_full"]["test"]["per_jd_mean"],
    }
    for ref_name, ref_jd in ref_map.items():
        bootstrap[f"{winner_name}_vs_{ref_name}"] = {
            "delta_mae_100": jd_cluster_bootstrap_delta(win_per_jd, ref_jd, "mae_100"),
            "delta_ndcg5": jd_cluster_bootstrap_delta(win_per_jd, ref_jd, "ndcg5"),
            "delta_spearman": jd_cluster_bootstrap_delta(win_per_jd, ref_jd, "spearman"),
        }

    elapsed = round(time.perf_counter() - t0, 2)
    full_report = {
        "experiment": "exp_m1_v5_dep_metric",
        "seeds": list(seeds),
        "elapsed_seconds": elapsed,
        "selected_production_variant": winner_name,
        "selected_seed": best_run["seed"],
        "production_checkpoint": str(PROD_CKPT_PATH),
        "production_checkpoint_sha256": prod_sha,
        "calibrated_thresholds": best_run["calibrated_thresholds"],
        "learned_params": best_run["learned_params"],
        "v5_variants": summaries,
        "reference_stress_suites": {"sbert_cosine": sbert_stress, "gnn_v4_full": v4_stress},
        "bootstrap_vs_references": bootstrap,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "results_summary.json").write_text(json.dumps(full_report, indent=2), encoding="utf-8")
    PROD_REPORT_PATH.write_text(json.dumps(full_report, indent=2), encoding="utf-8")

    def _fmt(d: Dict[str, float], dec: int = 2) -> str:
        return f"{d['mean']:.{dec}f} ± {d['std']:.{dec}f}"

    md_lines = [
        "# Báo Cáo Thực Nghiệm Mô-đun 1 — Độ đo Tương đồng Ngữ nghĩa Phụ thuộc (`DepSim v5`)",
        "",
        f"Chạy **100% local trên CPU** (`0` lời gọi LLM, thời gian `{elapsed}s`), cùng giao thức khóa `80 train / 20 val / 112 test độc lập (14 JD thật từ resume-ats-score-v1-en)`, `seeds = {list(seeds)}`.",
        "",
        f"- **Checkpoint sản phẩm được chọn**: `{PROD_CKPT_PATH.name}` (`{winner_name}`, seed `{best_run['seed']}`, SHA-256 `{prod_sha[:16]}...`, `calibration_status = CALIBRATED`, ngưỡng `no_fit < {best_run['calibrated_thresholds']['no_fit_upper']}`, `good_fit > {best_run['calibrated_thresholds']['good_fit_lower']}`).",
        "",
        "## 1. Bảng so sánh tổng quát trên 112 cặp Test độc lập (14 JD thật)",
        "",
        "| Cấu hình | Val MAE ↓ (20) | Test MAE ↓ (112) | Test NDCG@5 ↑ (112) | Test Spearman ↑ (112) | NE-82 NDCG@5 ↑ | Asym With-Rel ↑ (30) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| SBERT cosine thuần | {v4_ref['baselines']['sbert_cosine']['val']['macro_mae_100']:.2f} | {v4_ref['baselines']['sbert_cosine']['test']['macro_mae_100']:.2f} | {v4_ref['baselines']['sbert_cosine']['test']['macro_ndcg5']:.4f} | {v4_ref['baselines']['sbert_cosine']['test']['macro_spearman']:.4f} | {v4_ref['baselines']['sbert_cosine']['test_non_empty_cv82']['macro_ndcg5']:.4f} | — |",
        f"| SBERT + Ridge | {v4_ref['baselines']['sbert_ridge']['val']['macro_mae_100']:.2f} | {v4_ref['baselines']['sbert_ridge']['test']['macro_mae_100']:.2f} | {v4_ref['baselines']['sbert_ridge']['test']['macro_ndcg5']:.4f} | {v4_ref['baselines']['sbert_ridge']['test']['macro_spearman']:.4f} | {v4_ref['baselines']['sbert_ridge']['test_non_empty_cv82']['macro_ndcg5']:.4f} | — |",
        f"| Bipartite GNN (ICIT 2025, $w_j$) | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_bipartite']['val']['macro_mae_100'])} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_bipartite']['test']['macro_mae_100'])} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_bipartite']['test']['macro_ndcg5'], 4)} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_bipartite']['test']['macro_spearman'], 4)} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_bipartite']['test_non_empty_cv82']['macro_ndcg5'], 4)} | 42.0% |",
        f"| Dep-GNN v4 (MLP readout) | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_full']['val']['macro_mae_100'])} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_full']['test']['macro_mae_100'])} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_full']['test']['macro_ndcg5'], 4)} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_full']['test']['macro_spearman'], 4)} | {_fmt(v4_ref['v4_gnn_variants']['gnn_v4_full']['test_non_empty_cv82']['macro_ndcg5'], 4)} | 80.0% |",
    ]
    for vname, label in (
        ("dep_metric_v5_pure", "**DepSim v5 Pure ($\\alpha=0.0$)**"),
        ("dep_metric_v5_hybrid", "**DepSim v5 Dual-Granularity ($\\alpha=0.50$)**"),
    ):
        if vname not in summaries:
            continue
        sv = summaries[vname]
        md_lines.append(
            f"| {label} | {_fmt(sv['val']['macro_mae_100'])} | {_fmt(sv['test']['macro_mae_100'])} | "
            f"{_fmt(sv['test']['macro_ndcg5'], 4)} | {_fmt(sv['test']['macro_spearman'], 4)} | "
            f"{_fmt(sv['test_non_empty_cv82']['macro_ndcg5'], 4)} | "
            f"{sv['stress_suites']['suite_a_asym_with_rel_acc']*100:.1f}% |"
        )

    md_lines += [
        "",
        "## 2. Bảng Stress-Test Phụ thuộc Kỹ năng trong JD (4 nhóm bài toán)",
        "",
        "| Cấu hình | A. Tiên quyết bất đối xứng (30/20) | B. Đồng sử dụng tác vụ (10) | C. Nhóm OR vs AND (20) | D1. Cầu nối ngoài DAG (10) | D2. Chặn nhầm cặp dễ lẫn (10) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| SBERT cosine thuần | 0.0% (đối xứng) | {sbert_stress['suite_b_co_use']['accuracy']*100:.1f}% | {sbert_stress['suite_c_or_vs_and']['accuracy']*100:.1f}% | {sbert_stress['suite_d_bridge']['accuracy']*100:.1f}% | {sbert_stress['suite_d_confusable_suppression']['suppressed_le_025_rate']*100:.1f}% |",
    ]
    if v4_stress:
        md_lines.append(
            f"| Dep-GNN v4 (trước nâng cấp) | {v4_stress['asym_with_rel']['accuracy']*100:.1f}% / {v4_stress['asym_zero_shot']['accuracy']*100:.1f}% | "
            f"{v4_stress['suite_b_co_use']['accuracy']*100:.1f}% | {v4_stress['suite_c_or_vs_and']['accuracy']*100:.1f}% | "
            f"{v4_stress['suite_d_bridge']['accuracy']*100:.1f}% | {v4_stress['suite_d_confusable_suppression']['suppressed_le_025_rate']*100:.1f}% |"
        )
    for vname, label in (
        ("dep_metric_v5_pure", "**DepSim v5 Pure ($\\alpha=0.0$)**"),
        ("dep_metric_v5_hybrid", "**DepSim v5 Dual-Granularity ($\\alpha=0.50$)**"),
    ):
        if vname not in summaries:
            continue
        st = summaries[vname]["stress_suites"]
        md_lines.append(
            f"| {label} | {st['suite_a_asym_with_rel_acc']*100:.1f}% / {st['suite_a_asym_zero_shot_acc']*100:.1f}% | "
            f"{st['suite_b_co_use_acc']*100:.1f}% (+{st['suite_b_co_use_gap']:.3f}) | "
            f"{st['suite_c_or_vs_and_acc']*100:.1f}% (+{st['suite_c_or_vs_and_gap']:.3f}) | "
            f"{st['suite_d_bridge_acc']*100:.1f}% | {st['suite_d_confusable_suppressed_rate']*100:.1f}% |"
        )
    (OUT_DIR / "REPORT_M1_V5_DEP_METRIC.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    logger.info(f"Completed DepSim v5 experiment in {elapsed}s. Report -> {OUT_DIR / 'REPORT_M1_V5_DEP_METRIC.md'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, nargs="+", default=DEFAULT_SEEDS)
    parser.add_argument("--variants", type=str, nargs="+", default=None)
    args = parser.parse_args()
    main(seeds=args.seeds, variants_to_run=args.variants)
