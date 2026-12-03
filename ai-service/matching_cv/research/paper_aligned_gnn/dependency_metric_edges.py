"""Skill-dependency edges for the DepSim v5 semantic similarity metric (SBERT + GNN).

Adds three relations on top of the prerequisite DAG already exported by the graph builder:

* ``("skill", "co_used_with", "skill")``   JD skills that must be used together in one task
  (symmetric; ``edge_joint_evidence`` tells whether the CV evidences that joint task).
* ``("skill", "alternative_to", "skill")`` JD skills that are interchangeable (``OR`` group, symmetric).
* ``("skill", "semantic_bridge", "skill")`` Soft SBERT bridge from a CV-side skill to an unmatched JD
  skill that is semantically close but not covered by the prerequisite DAG (directed CV -> JD).

All edges are deterministic (no LLM). Confusable-but-distinct technologies (e.g. ``java`` vs
``javascript``) never receive a bridge edge and are masked out of the pairwise similarity candidates
unless a verified prerequisite relation links them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Sequence, Set, Tuple

import torch
import torch.nn.functional as F
from torch_geometric.data import HeteroData

from matching_cv.research.paper_aligned_gnn.shared_skill_matcher import are_confusable_distinct_skills

CO_USED_EDGE: Tuple[str, str, str] = ("skill", "co_used_with", "skill")
ALTERNATIVE_EDGE: Tuple[str, str, str] = ("skill", "alternative_to", "skill")
BRIDGE_EDGE: Tuple[str, str, str] = ("skill", "semantic_bridge", "skill")
PREREQUISITE_TO_EDGE: Tuple[str, str, str] = ("skill", "prerequisite_to", "skill")
PREREQUISITE_OF_EDGE: Tuple[str, str, str] = ("skill", "prerequisite_of", "skill")

DEPENDENCY_METRIC_EDGE_TYPES = frozenset({CO_USED_EDGE, ALTERNATIVE_EDGE, BRIDGE_EDGE})
SYMMETRIC_METRIC_EDGE_TYPES = frozenset({CO_USED_EDGE, ALTERNATIVE_EDGE})

MEMBERSHIP_RESUME_ONLY = 0
MEMBERSHIP_JOB_ONLY = 1
MEMBERSHIP_SHARED = 2

SEMANTIC_BRIDGE_MIN_COSINE = 0.72
MIN_EDGE_WEIGHT = 0.10


@dataclass(frozen=True)
class JointTask:
    """A JD requirement that uses several skills in one task and whether the CV evidences it."""

    skills: Tuple[int, ...]
    cv_supported: bool


def _membership(pyg: HeteroData) -> torch.Tensor:
    mem = getattr(pyg["skill"], "membership_code", None)
    if mem is None:
        raise ValueError("Skill nodes require 'membership_code' to attach dependency metric edges.")
    return mem.to(dtype=torch.long)


def _normalized_cosine(pyg: HeteroData) -> torch.Tensor:
    x = F.normalize(pyg["skill"].x.to(dtype=torch.float32), dim=1)
    return x @ x.T


def _store_edges(
    pyg: HeteroData,
    edge_type: Tuple[str, str, str],
    pairs: Sequence[Tuple[int, int]],
    weights: Sequence[float],
    joint_evidence: Sequence[bool] | None = None,
) -> None:
    store = pyg[edge_type]
    if pairs:
        store.edge_index = torch.tensor(
            [[p[0] for p in pairs], [p[1] for p in pairs]], dtype=torch.long
        )
        store.edge_attr = torch.tensor(list(weights), dtype=torch.float32).unsqueeze(1)
    else:
        store.edge_index = torch.empty((2, 0), dtype=torch.long)
        store.edge_attr = torch.empty((0, 1), dtype=torch.float32)
    store.edge_effective_weight = store.edge_attr.clone()
    if joint_evidence is not None:
        store.edge_joint_evidence = torch.tensor(list(joint_evidence), dtype=torch.bool)


def _edge_pairs(pyg: HeteroData, edge_type: Tuple[str, str, str]) -> Set[Tuple[int, int]]:
    if edge_type not in pyg.edge_types:
        return set()
    ei = pyg[edge_type].edge_index
    return set(zip(ei[0].tolist(), ei[1].tolist())) if ei.numel() else set()


def _related_pairs(pyg: HeteroData) -> Set[Tuple[int, int]]:
    """(CV-side source, JD-side target) pairs linked by a verified prerequisite relation."""
    return _edge_pairs(pyg, PREREQUISITE_TO_EDGE) | _edge_pairs(pyg, PREREQUISITE_OF_EDGE)


def add_semantic_bridges(pyg: HeteroData, min_cosine: float = SEMANTIC_BRIDGE_MIN_COSINE) -> int:
    """Directed CV-side -> JD-only edges for close, non-confusable skills outside the prerequisite DAG."""
    mem = _membership(pyg)
    cosine = _normalized_cosine(pyg)
    canonical = list(pyg["skill"].canonical_ids)
    related = _related_pairs(pyg)
    pairs: List[Tuple[int, int]] = []
    weights: List[float] = []
    for jd_idx in (mem == MEMBERSHIP_JOB_ONLY).nonzero().flatten().tolist():
        for cv_idx in (mem != MEMBERSHIP_JOB_ONLY).nonzero().flatten().tolist():
            weight = float(cosine[jd_idx, cv_idx])
            if cv_idx == jd_idx or weight < min_cosine or (cv_idx, jd_idx) in related:
                continue
            if are_confusable_distinct_skills(canonical[cv_idx], canonical[jd_idx]):
                continue
            pairs.append((cv_idx, jd_idx))
            weights.append(min(1.0, weight))
    _store_edges(pyg, BRIDGE_EDGE, pairs, weights)
    return len(pairs)


def _symmetric_pairs(groups: Iterable[Sequence[int]]) -> List[Tuple[int, int]]:
    seen: Set[Tuple[int, int]] = set()
    for group in groups:
        members = sorted(set(group))
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                seen.add((a, b))
                seen.add((b, a))
    return sorted(seen)


def add_alternative_groups(pyg: HeteroData, groups: Sequence[Sequence[int]]) -> int:
    """Symmetric edges between interchangeable JD skills (``OR`` groups)."""
    mem = _membership(pyg)
    cosine = _normalized_cosine(pyg)
    jd_groups = [[i for i in g if int(mem[i]) != MEMBERSHIP_RESUME_ONLY] for g in groups]
    pairs = _symmetric_pairs(g for g in jd_groups if len(set(g)) >= 2)
    weights = [max(MIN_EDGE_WEIGHT, min(1.0, float(cosine[a, b]))) for a, b in pairs]
    _store_edges(pyg, ALTERNATIVE_EDGE, pairs, weights)
    return len(pairs)


def add_joint_tasks(pyg: HeteroData, tasks: Sequence[JointTask]) -> int:
    """Symmetric edges between JD skills used together in one task, flagged with CV joint evidence."""
    mem = _membership(pyg)
    cosine = _normalized_cosine(pyg)
    supported: Dict[Tuple[int, int], bool] = {}
    for task in tasks:
        members = sorted({i for i in task.skills if int(mem[i]) != MEMBERSHIP_RESUME_ONLY})
        for a, b in _symmetric_pairs([members]):
            supported[(a, b)] = supported.get((a, b), False) or task.cv_supported
    pairs = sorted(supported)
    weights = [max(MIN_EDGE_WEIGHT, min(1.0, float(cosine[a, b]))) for a, b in pairs]
    _store_edges(pyg, CO_USED_EDGE, pairs, weights, [supported[p] for p in pairs])
    return len(pairs)


def set_soft_pair_mask(pyg: HeteroData) -> None:
    """Allowed (JD-only skill j, CV-side skill c) candidates for the pairwise similarity head."""
    mem = _membership(pyg)
    canonical = list(pyg["skill"].canonical_ids)
    related = _related_pairs(pyg)
    n = int(mem.numel())
    mask = torch.zeros((n, n), dtype=torch.bool)
    for jd_idx in (mem == MEMBERSHIP_JOB_ONLY).nonzero().flatten().tolist():
        for cv_idx in (mem != MEMBERSHIP_JOB_ONLY).nonzero().flatten().tolist():
            if cv_idx == jd_idx:
                continue
            blocked = are_confusable_distinct_skills(canonical[cv_idx], canonical[jd_idx])
            mask[jd_idx, cv_idx] = (not blocked) or (cv_idx, jd_idx) in related
    pyg["skill"].soft_pair_mask = mask


def attach_dependency_metric_edges(
    pyg: HeteroData,
    *,
    joint_tasks: Sequence[JointTask] = (),
    alternative_groups: Sequence[Sequence[int]] = (),
    min_bridge_cosine: float = SEMANTIC_BRIDGE_MIN_COSINE,
) -> Dict[str, Any]:
    """Attach all DepSim v5 relations to an exported hetero graph (idempotent) and return an audit."""
    if "skill" not in pyg.node_types or int(pyg["skill"].num_nodes) == 0:
        return {"enabled": False, "reason": "no_skill_nodes"}
    audit = {
        "enabled": True,
        "co_used_with": add_joint_tasks(pyg, joint_tasks),
        "alternative_to": add_alternative_groups(pyg, alternative_groups),
        "semantic_bridge": add_semantic_bridges(pyg, min_bridge_cosine),
    }
    set_soft_pair_mask(pyg)
    return audit
