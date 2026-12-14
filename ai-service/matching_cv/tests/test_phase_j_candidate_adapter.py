"""Exercise candidate inference through the deployed graph builder and checkpoint loader."""
import math
from pathlib import Path

import pytest

from matching_cv.app.services.gnn_inference_service import (
    GNNInferenceService, PAPER_ALIGNED_CKPT_PATH, PINNED_SBERT_MODEL_ID, PINNED_SBERT_REVISION,
)
from matching_cv.research.paper_aligned_gnn.graph_builder import PaperAlignedGraphBuilder
from matching_cv.research.paper_aligned_gnn.schemas import PaperAlignedGraphConfig, SkillInputItem


@pytest.fixture(scope="module", params=["v4_semantic_importance", "v5_dep_metric"])
def predictor(request):
    path = Path(PAPER_ALIGNED_CKPT_PATH).with_name(f"paper_aligned_hybrid_gnn_{request.param}.pt")
    return GNNInferenceService(checkpoint_path=str(path))


def test_checkpoint_metadata_and_model_reuse(predictor):
    model, meta = predictor.get_model()
    assert not model.training
    assert meta["architecture"] == "PaperAlignedHybridGNN"
    assert meta["stage3_embedding_model_name"] == PINNED_SBERT_MODEL_ID
    assert meta["stage3_embedding_model_revision"] == PINNED_SBERT_REVISION
    assert meta["stage3_embedding_dimension"] == 768
    assert (model.metric_head is not None) == ("v5_dep_metric" in meta["checkpoint_name"])
    assert predictor.get_model()[0] is model


def skills(side, ids):
    return [
        SkillInputItem(
            occurrence_id=f"{side}_{key}", canonical_skill_id=key, surface_name=key,
            source_document=side, evidence_sentences=[f"Used {key} in production."],
        )
        for key in ids
    ]


def infer(predictor, cv, jd, policy="policy_a_legacy"):
    builder = PaperAlignedGraphBuilder(PaperAlignedGraphConfig(graph_policy=policy, random_seed=42))
    graph, integrity = builder.build_graph_from_items(cv, jd, pair_id="offline")
    assert integrity.is_valid, integrity.errors
    assert graph.graph_policy == policy
    pyg, _, _ = builder.export_to_pyg(graph)
    prediction = predictor.predict_graph(pyg)
    assert math.isfinite(prediction.raw_score)
    assert 0 <= prediction.matching_score <= 1
    assert prediction.bounded_display_score == prediction.matching_score
    assert prediction.checkpoint_sha256 == predictor.get_model()[1]["checkpoint_sha256"]
    return list(graph.skill_nodes.values())


@pytest.mark.parametrize(("cv", "jd"), [
    (["python", "docker"], ["python", "kubernetes"]),
    (["python", "django"], ["java", "spring-boot"]),
    ([], []),
    ([f"skill-{i}" for i in range(60)], [f"skill-{i}" for i in range(20, 80)]),
    (["python"], ["python"]),
], ids=["one-shared", "no-overlap", "empty", "high-cardinality", "missing-proficiency"])
def test_candidate_graph_membership_and_score(predictor, cv, jd):
    nodes = infer(predictor, skills("CV", cv), skills("JD", jd))
    assert len(nodes) == len(set(cv) | set(jd))
    assert {n.canonical_skill_id for n in nodes if n.membership == "shared"} == set(cv) & set(jd)


def test_unanchored_implicit_skill_quarantine(predictor):
    cv = skills("CV", ["python", "leadership"])
    cv[1].extraction_type = "implicit"
    cv[1].evidence_sentences = []
    nodes = infer(predictor, cv, skills("JD", ["python"]))
    assert [n.canonical_skill_id for n in nodes] == ["python"]


def test_policy_b_inference(predictor):
    ids = ["python", "spring-boot"]
    nodes = infer(predictor, skills("CV", ids), skills("JD", ids), policy="policy_b_semantic")
    assert {n.canonical_skill_id for n in nodes if n.membership == "shared"} == set(ids)
