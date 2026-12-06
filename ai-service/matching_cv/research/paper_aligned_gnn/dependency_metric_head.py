"""Per-skill Dependency-Aware Semantic Similarity Metric Head (DepSim v5).

Computes a transparent, differentiable semantic similarity score for each JD skill using:
1. Initial SBERT embeddings (768D) and GNN-propagated contextual skill states (128D).
2. Directional skill dependency relations (prerequisite_to, prerequisite_of, semantic_bridge).
3. Joint-task co-use verification (co_used_with edges + edge_joint_evidence).
4. Disjunctive OR-group aggregation (alternative_to connected components via max pooling).
5. JSI importance-weighted readout across JD requirement units, optionally blended with the
   global document readout via `alpha`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.data import HeteroData

from matching_cv.research.paper_aligned_gnn.dependency_metric_edges import (
    ALTERNATIVE_EDGE,
    BRIDGE_EDGE,
    CO_USED_EDGE,
    MEMBERSHIP_JOB_ONLY,
    MEMBERSHIP_RESUME_ONLY,
    MEMBERSHIP_SHARED,
    PREREQUISITE_OF_EDGE,
    PREREQUISITE_TO_EDGE,
)

JOB_REQUIRES_EDGE: Tuple[str, str, str] = ("job", "requires_skill", "skill")

# Learned similarity logits: [bias, sbert_raw, gnn_raw, prereq_fwd, prereq_rev, bridge]
# sbert_raw and gnn_raw pass through softplus so similarity is monotone in embedding cosine.
DEFAULT_PAIR_THETA: Tuple[float, ...] = (-5.0, 4.2, 2.0, -0.5, 2.4, 1.4)
UNLINKED_COSINE_FLOOR = 0.65
CO_USE_DISCOUNT_MIN = 0.50
CO_USE_DISCOUNT_SPAN = 0.45
CO_USE_GATE_INIT = 0.0  # kappa = 0.50 + 0.45 * 0.5 = 0.725 at init


@dataclass(frozen=True)
class PerSkillSimilarityRecord:
    """Explainable per-JD-skill semantic similarity produced by DepSim v5."""

    jd_skill_idx: int
    jd_canonical_id: str
    similarity: float
    raw_sbert_cosine: Optional[float]
    gnn_cosine: Optional[float]
    matched_cv_idx: Optional[int]
    matched_cv_canonical_id: Optional[str]
    relation_type: str
    importance_weight: float
    or_group_id: Optional[str] = None
    co_used_joint_ratio: Optional[float] = None


def _edge_indicator_matrix(
    graph: HeteroData,
    edge_type: Tuple[str, str, str],
    num_skills: int,
    device: torch.device,
    dtype: torch.dtype,
) -> torch.Tensor:
    """Return [N, N] matrix where entry (dst_j, src_c) = 1.0 if directed edge src_c -> dst_j exists."""
    mat = torch.zeros((num_skills, num_skills), dtype=dtype, device=device)
    if edge_type not in graph.edge_types:
        return mat
    ei = graph[edge_type].edge_index
    if ei is None or ei.numel() == 0:
        return mat
    ei = ei.to(device=device)
    mat[ei[1], ei[0]] = 1.0
    return mat


def _jd_importance_weights(
    graph: HeteroData,
    num_skills: int,
    device: torch.device,
    dtype: torch.dtype,
) -> torch.Tensor:
    """Extract per-skill JSI importance weights w_j (fallback 1.0) indexed by skill node id."""
    weights = torch.ones((num_skills,), dtype=dtype, device=device)
    if JOB_REQUIRES_EDGE not in graph.edge_types:
        return weights
    store = graph[JOB_REQUIRES_EDGE]
    ei = getattr(store, "edge_index", None)
    if ei is None or ei.numel() == 0:
        return weights
    dst = ei[1].to(device=device)
    ea = getattr(store, "edge_attr", None)
    hp = getattr(store, "edge_has_proficiency", None)
    if ea is not None and ea.numel() == dst.numel():
        w_edge = ea.view(-1).to(dtype=dtype, device=device).clone()
        if hp is not None and hp.numel() == dst.numel():
            missing = ~hp.view(-1).to(device=device).bool()
            w_edge[missing] = 1.0
        w_edge = w_edge.clamp(min=0.05)
        weights[dst] = w_edge
    return weights


def _alternative_components(
    graph: HeteroData,
    jd_indices: Sequence[int],
) -> List[List[int]]:
    """Partition JD skill indices into OR-group connected components using alternative_to edges."""
    jd_set = set(jd_indices)
    adj: Dict[int, Set[int]] = {i: set() for i in jd_indices}
    if ALTERNATIVE_EDGE in graph.edge_types:
        ei = graph[ALTERNATIVE_EDGE].edge_index
        if ei is not None and ei.numel() > 0:
            for u, v in zip(ei[0].tolist(), ei[1].tolist()):
                if u in jd_set and v in jd_set and u != v:
                    adj[u].add(v)
                    adj[v].add(u)

    visited: Set[int] = set()
    components: List[List[int]] = []
    for idx in jd_indices:
        if idx in visited:
            continue
        comp: List[int] = []
        stack = [idx]
        while stack:
            curr = stack.pop()
            if curr in visited:
                continue
            visited.add(curr)
            comp.append(curr)
            stack.extend(adj[curr] - visited)
        components.append(sorted(comp))
    return components


def _co_use_joint_ratios(
    graph: HeteroData,
    num_skills: int,
    device: torch.device,
    dtype: torch.dtype,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Return (has_co_use [N] bool, joint_evidence_ratio [N] float in [0, 1])."""
    has_co_use = torch.zeros((num_skills,), dtype=torch.bool, device=device)
    ratio = torch.ones((num_skills,), dtype=dtype, device=device)
    if CO_USED_EDGE not in graph.edge_types:
        return has_co_use, ratio
    store = graph[CO_USED_EDGE]
    ei = getattr(store, "edge_index", None)
    if ei is None or ei.numel() == 0:
        return has_co_use, ratio

    dst = ei[1].to(device=device)
    joint_ev = getattr(store, "edge_joint_evidence", None)
    ev_vals = (
        joint_ev.view(-1).to(dtype=dtype, device=device)
        if joint_ev is not None and joint_ev.numel() == dst.numel()
        else torch.ones((dst.numel(),), dtype=dtype, device=device)
    )
    counts = torch.zeros((num_skills,), dtype=dtype, device=device)
    counts.index_add_(0, dst, torch.ones_like(ev_vals))
    supported = torch.zeros((num_skills,), dtype=dtype, device=device)
    supported.index_add_(0, dst, ev_vals)

    has_co_use = counts > 0
    ratio = torch.where(has_co_use, supported / counts.clamp(min=1.0), ratio)
    return has_co_use, ratio


def _resolve_soft_pair_mask(
    graph: HeteroData,
    mem: torch.Tensor,
    device: torch.device,
) -> torch.Tensor:
    """Return [N, N] boolean mask of allowed (jd_only j, cv_side c) similarity candidates."""
    existing = getattr(graph["skill"], "soft_pair_mask", None)
    num_skills = int(mem.numel())
    if existing is not None and tuple(existing.shape) == (num_skills, num_skills):
        return existing.to(device=device, dtype=torch.bool)
    jd_only = (mem == MEMBERSHIP_JOB_ONLY).unsqueeze(1)
    cv_side = (mem != MEMBERSHIP_JOB_ONLY).unsqueeze(0)
    eye = torch.eye(num_skills, dtype=torch.bool, device=device)
    return jd_only & cv_side & (~eye)


class DependencyMetricHead(nn.Module):
    """Differentiable SBERT + GNN per-skill semantic similarity & JSI-weighted metric readout."""

    def __init__(self, hidden_dim: int, alpha: float = 0.0) -> None:
        super().__init__()
        self.hidden_dim = hidden_dim
        self.alpha = float(max(0.0, min(1.0, alpha)))

        # Metric projection P on GNN skill embeddings, initialized near identity so cosine is well-behaved at epoch 0.
        self.gnn_proj = nn.Linear(hidden_dim, hidden_dim, bias=False)
        nn.init.eye_(self.gnn_proj.weight)

        self.pair_theta = nn.Parameter(torch.tensor(DEFAULT_PAIR_THETA, dtype=torch.float32))
        self.co_use_gate = nn.Parameter(torch.tensor(CO_USE_GATE_INIT, dtype=torch.float32))

    def _compute_pair_matrix(
        self,
        x_sbert: torch.Tensor,
        h_gnn: torch.Tensor,
        graph: HeteroData,
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, Dict[str, torch.Tensor]]:
        """Compute [N, N] directed similarity matrix s(j <- c) alongside SBERT/GNN cosines."""
        num_skills = int(h_gnn.size(0))
        device, dtype = h_gnn.device, h_gnn.dtype

        x_norm = F.normalize(x_sbert.to(device=device, dtype=dtype), dim=-1)
        h_proj = F.normalize(self.gnn_proj(h_gnn), dim=-1)

        cos_sbert = (x_norm @ x_norm.T).clamp(min=0.0, max=1.0)
        cos_gnn = (h_proj @ h_proj.T).clamp(min=0.0, max=1.0)

        rel_fwd = _edge_indicator_matrix(graph, PREREQUISITE_TO_EDGE, num_skills, device, dtype)
        rel_rev = _edge_indicator_matrix(graph, PREREQUISITE_OF_EDGE, num_skills, device, dtype)
        rel_bridge = _edge_indicator_matrix(graph, BRIDGE_EDGE, num_skills, device, dtype)
        has_edge = (rel_fwd + rel_rev + rel_bridge) > 0.5

        span = max(1e-4, 1.0 - UNLINKED_COSINE_FLOOR)
        eff_sbert = torch.where(has_edge, cos_sbert, F.relu(cos_sbert - UNLINKED_COSINE_FLOOR) / span)
        eff_gnn = torch.where(has_edge, cos_gnn, F.relu(cos_gnn - UNLINKED_COSINE_FLOOR) / span)

        bias = self.pair_theta[0]
        w_sbert = F.softplus(self.pair_theta[1])
        w_gnn = F.softplus(self.pair_theta[2])
        w_fwd = self.pair_theta[3]
        w_rev = self.pair_theta[4]
        w_bridge = self.pair_theta[5]

        logits = (
            bias
            + w_sbert * eff_sbert
            + w_gnn * eff_gnn
            + w_fwd * rel_fwd
            + w_rev * rel_rev
            + w_bridge * rel_bridge
        )
        pair_sim = torch.sigmoid(logits)
        rel_mats = {"fwd": rel_fwd, "rev": rel_rev, "bridge": rel_bridge}
        return pair_sim, cos_sbert, cos_gnn, rel_mats

    def forward(
        self,
        graph: HeteroData,
        h_skill: torch.Tensor,
        doc_raw_score: torch.Tensor,
    ) -> Dict[str, Any]:
        """Compute per-skill similarities, OR-group weighted metric score, and blended score."""
        device, dtype = h_skill.device, h_skill.dtype
        num_skills = int(h_skill.size(0))
        zero_score = torch.zeros((1,), dtype=dtype, device=device)

        if num_skills == 0:
            return {
                "metric_score": zero_score,
                "final_score": zero_score if self.alpha == 0.0 else self.alpha * torch.sigmoid(doc_raw_score.view(-1)),
                "per_skill_similarities": [],
                "or_groups_evaluated": 0,
            }

        mem = getattr(graph["skill"], "membership_code", None)
        if mem is None or int(mem.numel()) != num_skills:
            # Fallback for graphs without membership codes: defer cleanly to document score.
            return {
                "metric_score": doc_raw_score.view(-1),
                "final_score": doc_raw_score.view(-1),
                "per_skill_similarities": [],
                "or_groups_evaluated": 0,
            }

        mem = mem.to(device=device, dtype=torch.long)
        jd_indices = (mem != MEMBERSHIP_RESUME_ONLY).nonzero().flatten().tolist()
        cv_indices = (mem != MEMBERSHIP_JOB_ONLY).nonzero().flatten().tolist()
        if not jd_indices:
            return {
                "metric_score": zero_score,
                "final_score": zero_score,
                "per_skill_similarities": [],
                "or_groups_evaluated": 0,
            }

        pair_sim, cos_sbert, cos_gnn, rel_mats = self._compute_pair_matrix(graph["skill"].x, h_skill, graph)
        pair_mask = _resolve_soft_pair_mask(graph, mem, device)
        has_co_use, joint_ratio = _co_use_joint_ratios(graph, num_skills, device, dtype)
        jd_weights = _jd_importance_weights(graph, num_skills, device, dtype)
        kappa = CO_USE_DISCOUNT_MIN + CO_USE_DISCOUNT_SPAN * torch.sigmoid(self.co_use_gate)

        masked_sim = torch.where(pair_mask, pair_sim, torch.full_like(pair_sim, -1.0))
        best_vals, best_cv_idx = masked_sim.max(dim=1)
        has_valid_cv = pair_mask.any(dim=1)

        per_skill_tensor: Dict[int, torch.Tensor] = {}
        canonical_ids = list(getattr(graph["skill"], "canonical_ids", [f"skill_{i}" for i in range(num_skills)]))

        for j in jd_indices:
            if int(mem[j].item()) == MEMBERSHIP_SHARED:
                base_sim = torch.tensor(1.0, dtype=dtype, device=device)
            elif cv_indices and bool(has_valid_cv[j].item()):
                base_sim = best_vals[j].clamp(min=0.0, max=1.0)
            else:
                base_sim = torch.tensor(0.0, dtype=dtype, device=device)

            if bool(has_co_use[j].item()):
                co_factor = kappa + (1.0 - kappa) * joint_ratio[j]
                eff_sim = (base_sim * co_factor).clamp(min=0.0, max=1.0)
            else:
                eff_sim = base_sim
            per_skill_tensor[j] = eff_sim

        # Aggregate disjunctive OR groups via max pooling, then importance-weighted average across JD groups.
        components = _alternative_components(graph, jd_indices)
        group_id_by_skill: Dict[int, Optional[str]] = {}
        weighted_num = torch.tensor(0.0, dtype=dtype, device=device)
        weight_den = torch.tensor(0.0, dtype=dtype, device=device)
        or_group_count = 0

        for comp_idx, comp in enumerate(components):
            is_or = len(comp) > 1
            gid = f"or_group_{comp_idx}" if is_or else None
            if is_or:
                or_group_count += 1
            for s_idx in comp:
                group_id_by_skill[s_idx] = gid

            comp_sims = torch.stack([per_skill_tensor[i] for i in comp])
            comp_weights = torch.stack([jd_weights[i] for i in comp])
            g_sim = comp_sims.max() if is_or else comp_sims[0]
            g_w = comp_weights.max() if is_or else comp_weights[0]
            weighted_num = weighted_num + g_w * g_sim
            weight_den = weight_den + g_w

        metric_score = (weighted_num / weight_den.clamp(min=1e-8)).view(1)
        if self.alpha > 0.0:
            doc_score = torch.sigmoid(doc_raw_score.view(1))
            final_score = (
                doc_score
                if not cv_indices
                else (1.0 - self.alpha) * metric_score + self.alpha * doc_score
            )
        else:
            final_score = metric_score

        if self.training:
            return {
                "metric_score": metric_score,
                "final_score": final_score,
                "per_skill_similarities": [],
                "or_groups_evaluated": or_group_count,
            }

        records: List[Dict[str, Any]] = []
        for j in jd_indices:
            cid_j = str(canonical_ids[j]) if j < len(canonical_ids) else f"skill_{j}"
            sim_val = round(float(per_skill_tensor[j].detach().item()), 6)
            w_val = round(float(jd_weights[j].detach().item()), 4)
            co_ratio = round(float(joint_ratio[j].detach().item()), 4) if bool(has_co_use[j].item()) else None

            if int(mem[j].item()) == MEMBERSHIP_SHARED:
                records.append({
                    "jd_skill_idx": j,
                    "jd_canonical_id": cid_j,
                    "similarity": sim_val,
                    "raw_sbert_cosine": 1.0,
                    "gnn_cosine": 1.0,
                    "matched_cv_idx": j,
                    "matched_cv_canonical_id": cid_j,
                    "relation_type": "exact_shared",
                    "importance_weight": w_val,
                    "or_group_id": group_id_by_skill.get(j),
                    "co_used_joint_ratio": co_ratio,
                })
            elif cv_indices and bool(has_valid_cv[j].item()):
                c = int(best_cv_idx[j].item())
                cid_c = str(canonical_ids[c]) if c < len(canonical_ids) else f"skill_{c}"
                if float(rel_mats["rev"][j, c].item()) > 0.5:
                    rel_type = "cv_supersedes_jd"
                elif float(rel_mats["fwd"][j, c].item()) > 0.5:
                    rel_type = "cv_is_prerequisite_only"
                elif float(rel_mats["bridge"][j, c].item()) > 0.5:
                    rel_type = "semantic_bridge"
                else:
                    rel_type = "semantic_soft"
                records.append({
                    "jd_skill_idx": j,
                    "jd_canonical_id": cid_j,
                    "similarity": sim_val,
                    "raw_sbert_cosine": round(float(cos_sbert[j, c].detach().item()), 6),
                    "gnn_cosine": round(float(cos_gnn[j, c].detach().item()), 6),
                    "matched_cv_idx": c,
                    "matched_cv_canonical_id": cid_c,
                    "relation_type": rel_type,
                    "importance_weight": w_val,
                    "or_group_id": group_id_by_skill.get(j),
                    "co_used_joint_ratio": co_ratio,
                })
            else:
                records.append({
                    "jd_skill_idx": j,
                    "jd_canonical_id": cid_j,
                    "similarity": 0.0,
                    "raw_sbert_cosine": None,
                    "gnn_cosine": None,
                    "matched_cv_idx": None,
                    "matched_cv_canonical_id": None,
                    "relation_type": "unmatched",
                    "importance_weight": w_val,
                    "or_group_id": group_id_by_skill.get(j),
                    "co_used_joint_ratio": co_ratio,
                })

        return {
            "metric_score": metric_score,
            "final_score": final_score,
            "per_skill_similarities": records,
            "or_groups_evaluated": or_group_count,
        }
