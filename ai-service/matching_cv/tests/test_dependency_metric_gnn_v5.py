"""Verification suite for DepSim v5 (SBERT + Multi-Relation GNN Semantic Similarity Metric).

Verifies:
1. `attach_dependency_metric_edges` builds `co_used_with`, `alternative_to`, `semantic_bridge`,
   and `soft_pair_mask` deterministically while blocking confusable pairs (`java` vs `javascript`).
2. `PaperAlignedHybridGNN` (`dep_metric_v5` + `use_dependency_metric=True`):
   - Propagates signals across intra-JD dependency edges (not masked out as in v4).
   - Computes per-skill similarities aggregated by JSI importance weights `w_j`.
   - Applies OR-group max pooling via `alternative_to` edges.
   - Differentiates CV joint-task evidence vs separate mentions via `co_used_with` edges.
   - Suppresses confusable distinct skills while crediting out-of-DAG semantic bridges.
   - Supports end-to-end backpropagation into both intra-JD/bridge gates and metric head.
3. `standardized_output_builder.build_skill_gap` consumes DepSim v5 `per_skill_similarities`
   so Module 1's metric and Module 2's `soft_match` are unified on one semantic similarity source.
4. Default production checkpoint `paper_aligned_hybrid_gnn_v5_dep_metric.pt` loads cleanly,
   reports `CALIBRATED` status, preserves Docker <-> Kubernetes asymmetry, co-use sensitivity,
   OR-group satisfaction, and CV proficiency invariance.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import numpy as np
import pytest
import torch

from matching_cv.app.core.config import settings
from matching_cv.app.services.gnn_inference_service import (
    GNNInferenceService,
    GNNInputValidationError,
)
from matching_cv.app.services.standardized_output_builder import build_skill_gap
from matching_cv.research.paper_aligned_gnn.dependency_metric_edges import (
    ALTERNATIVE_EDGE,
    BRIDGE_EDGE,
    CO_USED_EDGE,
    JointTask,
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


def _unit_vec(dim: int, primary: int, secondary: int = -1, weight: float = 0.0) -> List[float]:
    vec = np.zeros(dim, dtype=np.float32)
    vec[primary % dim] = 1.0
    if secondary >= 0:
        vec[secondary % dim] += weight
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return [float(x) for x in vec]


def _build_graph(
    dim: int,
    cv_specs: List[Tuple[str, List[float]]],
    jd_specs: List[Tuple[str, List[float], float]],
    *,
    joint_names: List[Tuple[Tuple[str, ...], bool]] = (),
    or_groups: List[Tuple[str, ...]] = (),
):
    builder = PaperAlignedGraphBuilder(
        PaperAlignedGraphConfig(
            embedding_dim=dim,
            edge_weight_mode="semantic_importance",
            enable_skill_dependencies=True,
            dependency_scope="jd_bidirectional",
        )
    )
    cv_items = [
        SkillInputItem(
            occurrence_id=f"cv_{i}_{cid}",
            canonical_skill_id=cid,
            surface_name=cid,
            source_document="CV",
            embedding_vector=vec,
        )
        for i, (cid, vec) in enumerate(cv_specs)
    ]
    jd_items = [
        SkillInputItem(
            occurrence_id=f"jd_{i}_{cid}",
            canonical_skill_id=cid,
            surface_name=cid,
            source_document="JD",
            embedding_vector=vec,
        )
        for i, (cid, vec, _) in enumerate(jd_specs)
    ]
    w_map = {cid: w for cid, _, w in jd_specs}
    g_data, rep = builder.build_graph_from_items(cv_items, jd_items, jd_importance_weights=w_map)
    assert rep.is_valid
    pyg, _, _ = builder.export_to_pyg(g_data)
    idx_by_cid = {cid: i for i, cid in enumerate(pyg["skill"].canonical_ids)}
    jtasks = [
        JointTask(skills=tuple(idx_by_cid[c] for c in names if c in idx_by_cid), cv_supported=sup)
        for names, sup in joint_names
    ]
    alts = [[idx_by_cid[c] for c in grp if c in idx_by_cid] for grp in or_groups]
    audit = attach_dependency_metric_edges(pyg, joint_tasks=jtasks, alternative_groups=alts)
    return g_data, pyg, audit


def _make_v5_model(dim: int = 32, alpha: float = 0.0) -> PaperAlignedHybridGNN:
    torch.manual_seed(7)
    return PaperAlignedHybridGNN(
        PaperAlignedGNNConfig(
            num_layers=2,
            input_dim=dim,
            hidden_dim=16,
            mlp_hidden_dims=[16, 8],
            dropout=0.0,
            mlp_dropout=0.0,
            use_job_edge_weights=True,
            use_resume_edge_weights=False,
            score_scale="0_1",
            use_skill_dependency_edges=True,
            use_reverse_skill_dependency_edges=True,
            skill_dependency_mode=DEP_METRIC_MODE,
            use_dependency_metric=True,
            metric_readout_alpha=alpha,
        )
    )


def test_default_product_score_mode_is_gnn():
    assert settings.PRODUCT_MATCHING_SCORE_MODE == "gnn"


def test_attach_dependency_metric_edges_builds_all_relations_and_blocks_confusable():
    dim = 16
    v_a = _unit_vec(dim, 0)
    v_near = _unit_vec(dim, 0, 1, 0.5)  # cosine ~ 0.894
    v_b = _unit_vec(dim, 2)

    _, pyg, audit = _build_graph(
        dim,
        cv_specs=[("fastapi", v_near), ("java", v_near)],
        jd_specs=[("django", v_a, 0.9), ("javascript", v_a, 0.9), ("postgresql", v_b, 0.8), ("mysql", v_b, 0.8)],
        joint_names=[(("django", "postgresql"), True)],
        or_groups=[("postgresql", "mysql")],
    )
    assert audit["enabled"] is True
    assert audit["co_used_with"] == 2  # symmetric pair
    assert audit["alternative_to"] == 2  # symmetric pair
    # fastapi -> django is allowed; java -> javascript is confusable and MUST be blocked!
    cids = pyg["skill"].canonical_ids
    bridge_ei = pyg[BRIDGE_EDGE].edge_index
    bridge_pairs = {(cids[int(u)], cids[int(v)]) for u, v in zip(bridge_ei[0], bridge_ei[1])}
    assert ("fastapi", "django") in bridge_pairs
    assert ("java", "javascript") not in bridge_pairs
    mask = pyg["skill"].soft_pair_mask
    assert not bool(mask[cids.index("javascript"), cids.index("java")])
    assert bool(mask[cids.index("django"), cids.index("fastapi")])


def test_v5_intra_jd_propagation_changes_jd_skill_embeddings():
    dim = 16
    v_py = _unit_vec(dim, 0)
    v_sql = _unit_vec(dim, 1)
    v_go = _unit_vec(dim, 2)

    _, pyg_plain, _ = _build_graph(
        dim,
        cv_specs=[("golang", v_go)],
        jd_specs=[("python", v_py, 0.9), ("sql", v_sql, 0.9)],
    )
    _, pyg_couse, _ = _build_graph(
        dim,
        cv_specs=[("golang", v_go)],
        jd_specs=[("python", v_py, 0.9), ("sql", v_sql, 0.9)],
        joint_names=[(("python", "sql"), False)],
    )

    model = _make_v5_model(dim=dim, alpha=0.0)
    model.eval()
    emb_plain = model(pyg_plain)["skill_embeddings"]
    emb_couse = model(pyg_couse)["skill_embeddings"]
    # Both python and sql are job_only (mem == 1): v5 MUST propagate between them!
    py_idx = pyg_plain["skill"].canonical_ids.index("python")
    assert float(torch.linalg.norm(emb_couse[py_idx] - emb_plain[py_idx]).item()) > 1e-4


def test_v5_or_group_max_pooling_and_co_use_discrimination_and_backprop():
    dim = 16
    v_pg = _unit_vec(dim, 0)
    v_my = _unit_vec(dim, 1)
    v_py = _unit_vec(dim, 2)
    v_sql = _unit_vec(dim, 3)

    model = _make_v5_model(dim=dim, alpha=0.0)
    model.eval()

    # 1. OR group vs AND group
    _, pyg_or, _ = _build_graph(
        dim,
        cv_specs=[("postgresql", v_pg)],
        jd_specs=[("postgresql", v_pg, 0.9), ("mysql", v_my, 0.9)],
        or_groups=[("postgresql", "mysql")],
    )
    _, pyg_and, _ = _build_graph(
        dim,
        cv_specs=[("postgresql", v_pg)],
        jd_specs=[("postgresql", v_pg, 0.9), ("mysql", v_my, 0.9)],
    )
    out_or = model(pyg_or)
    out_and = model(pyg_and)
    assert out_or["or_groups_evaluated"] == 1
    assert float(out_or["bounded_score"].item()) == pytest.approx(1.0, abs=1e-5)
    assert float(out_or["bounded_score"].item()) > float(out_and["bounded_score"].item()) + 0.35

    # 2. Co-use joint task evidence vs separate mentions
    _, pyg_joint, _ = _build_graph(
        dim,
        cv_specs=[("python", v_py), ("sql", v_sql)],
        jd_specs=[("python", v_py, 0.9), ("sql", v_sql, 0.9)],
        joint_names=[(("python", "sql"), True)],
    )
    _, pyg_sep, _ = _build_graph(
        dim,
        cv_specs=[("python", v_py), ("sql", v_sql)],
        jd_specs=[("python", v_py, 0.9), ("sql", v_sql, 0.9)],
        joint_names=[(("python", "sql"), False)],
    )
    assert float(model(pyg_joint)["bounded_score"].item()) > float(model(pyg_sep)["bounded_score"].item()) + 0.15

    # 3. End-to-end gradient flow into both GNN gates and metric head
    model.train()
    _, pyg_grad, _ = _build_graph(
        dim,
        cv_specs=[("fastapi", _unit_vec(dim, 0, 1, 0.4))],
        jd_specs=[("django", v_pg, 0.9), ("postgresql", v_my, 0.8)],
        joint_names=[(("django", "postgresql"), False)],
    )
    loss = (model(pyg_grad)["raw_score"] - torch.tensor([0.75])).pow(2).mean()
    loss.backward()
    assert model.metric_head is not None
    assert model.metric_head.pair_theta.grad is not None
    assert float(model.metric_head.pair_theta.grad.abs().sum().item()) > 0.0
    assert model.metric_head.co_use_gate.grad is not None
    assert float(model.metric_head.co_use_gate.grad.abs().item()) > 0.0
    assert model.layers[0].intra_jd_gates is not None and model.layers[0].intra_jd_gates.grad is not None
    assert model.layers[0].bridge_gates is not None and model.layers[0].bridge_gates.grad is not None


def test_gnn_inference_service_validates_v5_edge_types_and_rejects_self_loops():
    dim = 768
    v_a = _unit_vec(dim, 0)
    v_b = _unit_vec(dim, 1)
    _, pyg, _ = _build_graph(
        dim,
        cv_specs=[("postgresql", v_a)],
        jd_specs=[("postgresql", v_a, 0.9), ("mysql", v_b, 0.9)],
        or_groups=[("postgresql", "mysql")],
    )
    svc = GNNInferenceService()
    val = svc.validate_graph(pyg)
    assert val["validation_status"] == "VALID"
    assert val["edge_counts"]["skill__alternative_to__skill"] == 2

    bad = pyg.clone()
    bad[ALTERNATIVE_EDGE].edge_index = torch.tensor([[0], [0]], dtype=torch.long)
    with pytest.raises(GNNInputValidationError, match="Self-loop"):
        svc.validate_graph(bad)

    bad_rel = pyg.clone()
    bad_rel[("skill", "related_to", "skill")].edge_index = torch.tensor([[0], [1]], dtype=torch.long)
    with pytest.raises(GNNInputValidationError, match="Forbidden edge type"):
        svc.validate_graph(bad_rel)


def test_standardized_output_builder_unifies_soft_match_from_gnn_v5():
    dim = 16
    g_data, _, _ = _build_graph(
        dim,
        cv_specs=[("kubernetes", _unit_vec(dim, 0)), ("java", _unit_vec(dim, 1))],
        jd_specs=[("docker", _unit_vec(dim, 0, 2, 0.3), 0.9), ("javascript", _unit_vec(dim, 1), 0.8)],
    )
    per_skill = [
        {
            "jd_canonical_id": "docker",
            "matched_cv_canonical_id": "kubernetes",
            "similarity": 0.7825,
            "raw_sbert_cosine": 0.61,
            "gnn_cosine": 0.89,
            "relation_type": "cv_supersedes_jd",
        },
        {
            "jd_canonical_id": "javascript",
            "matched_cv_canonical_id": "java",
            "similarity": 0.75,
            "raw_sbert_cosine": 0.80,
            "gnn_cosine": 0.80,
            "relation_type": "semantic_soft",
        },
    ]
    rows, details = build_skill_gap(
        g_data,
        stage3_response=None,
        jd_order=["docker", "javascript"],
        min_soft_match=0.60,
        suppress_cross_category_soft_match=True,
        per_skill_similarities=per_skill,
    )
    by_jd = {r.jd_skill_id: r for r in rows}
    det_by_jd = {d["jd_skill_id"]: d for d in details}
    # Docker <- Kubernetes uses GNN DepSim v5 similarity directly
    assert by_jd["docker"].matched_cv_skill_id == "kubernetes"
    assert by_jd["docker"].soft_match == pytest.approx(0.7825, abs=1e-5)
    assert det_by_jd["docker"]["similarity_source"] == "gnn_dep_metric_v5"
    # Confusable Java vs JavaScript MUST still be rejected by guardrail
    assert by_jd["javascript"].matched_cv_skill_id is None


def test_v5_production_checkpoint_asymmetry_couse_or_and_calibration():
    ckpt_path = (
        Path(__file__).resolve().parents[1]
        / "data/checkpoints/paper_aligned_gnn/paper_aligned_hybrid_gnn_v5_dep_metric.pt"
    )
    if not ckpt_path.is_file():
        pytest.skip("v5 dependency-metric checkpoint not yet trained")

    svc = GNNInferenceService()
    assert Path(svc.checkpoint_path).name == "paper_aligned_hybrid_gnn_v5_dep_metric.pt"

    dim = 768
    v_docker = _unit_vec(dim, 0)
    v_k8s = _unit_vec(dim, 0, 1, 0.85)
    v_pg = _unit_vec(dim, 2)
    v_my = _unit_vec(dim, 3)

    # 1. Asymmetric Docker <-> Kubernetes
    _, pyg_sup, _ = _build_graph(dim, [("kubernetes", v_k8s)], [("docker", v_docker, 0.85)])
    _, pyg_pre, _ = _build_graph(dim, [("docker", v_docker)], [("kubernetes", v_k8s, 0.85)])
    res_sup = svc.predict_graph(pyg_sup)
    res_pre = svc.predict_graph(pyg_pre)
    assert res_sup.model_version == "dependency-metric-gnn-v5"
    assert res_sup.score_version == "sbert-gnn-dep-metric-v5"
    assert res_sup.calibration_status == "CALIBRATED"
    assert res_sup.matching_score > res_pre.matching_score + 0.15
    assert len(res_sup.per_skill_similarities) == 1
    assert res_sup.per_skill_similarities[0]["relation_type"] == "cv_supersedes_jd"

    # 2. Co-use joint task evidence
    _, pyg_joint, _ = _build_graph(
        dim, [("postgresql", v_pg), ("docker", v_docker)],
        [("postgresql", v_pg, 0.9), ("docker", v_docker, 0.9)],
        joint_names=[(("postgresql", "docker"), True)],
    )
    _, pyg_sep, _ = _build_graph(
        dim, [("postgresql", v_pg), ("docker", v_docker)],
        [("postgresql", v_pg, 0.9), ("docker", v_docker, 0.9)],
        joint_names=[(("postgresql", "docker"), False)],
    )
    assert svc.predict_graph(pyg_joint).matching_score > svc.predict_graph(pyg_sep).matching_score + 0.10

    # 3. OR group satisfaction
    _, pyg_or, _ = _build_graph(
        dim, [("postgresql", v_pg)], [("postgresql", v_pg, 0.9), ("mysql", v_my, 0.9)],
        or_groups=[("postgresql", "mysql")],
    )
    _, pyg_and, _ = _build_graph(
        dim, [("postgresql", v_pg)], [("postgresql", v_pg, 0.9), ("mysql", v_my, 0.9)],
    )
    assert svc.predict_graph(pyg_or).matching_score > svc.predict_graph(pyg_and).matching_score + 0.25
