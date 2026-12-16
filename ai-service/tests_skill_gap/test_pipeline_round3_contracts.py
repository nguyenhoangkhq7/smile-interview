"""Contracts for lean projections and the original compatibility entry points."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from matching_cv.app.schemas.gnn_inference import GNNInferenceResponse
from matching_cv.app.schemas.pipeline import PipelineMatchingResult
from matching_cv.app.services import standardized_output_builder as output
from matching_cv.app.services.pipeline_response_mapper import PipelineResponseMapper


@pytest.mark.parametrize(("payload", "expected"), [
    (None, None), ([], []), ({}, {}),
    ({"matching_score": 0}, {"matching_score": 0, "bounded_display_score": 0}),
    ({"bounded_display_score": None}, {"bounded_display_score": None, "matching_score": None}),
    ({"matching_score": 0.4, "bounded_display_score": 0.8}, {"matching_score": 0.4, "bounded_display_score": 0.8}),
    ({"raw_score": 0}, {"raw_score": 0, "raw_model_score": 0}),
    ({"raw_model_score": -2, "raw_score": None}, {"raw_model_score": -2, "raw_score": -2}),
    ({"raw_score": 3, "raw_model_score": 4}, {"raw_score": 3, "raw_model_score": 4}),
    ({"raw_score": None}, {"raw_score": None}),
])
@pytest.mark.parametrize("schema", [GNNInferenceResponse, PipelineMatchingResult])
def test_score_alias_validators_keep_precedence_and_in_place_identity(schema, payload, expected):
    original = deepcopy(payload)
    result = schema.sync_scores(original)
    assert result is original
    assert result == expected


@pytest.fixture
def matching_case():
    def node(identifier, cv=None, jd=None):
        return SimpleNamespace(
            node_id=identifier, cv_canonical_id=cv, jd_canonical_id=jd,
            cv_occurrence_ids=[identifier] if cv else [], jd_occurrence_ids=[identifier] if jd else [],
            cosine_similarity_if_shared=0.8, merge_decision=SimpleNamespace(merge_reason="same_canonical_id"),
        )

    graph = SimpleNamespace(skill_nodes={
        "shared": node("shared", "postgresql", "postgresql"),
        "cv": node("cv", "kubernetes"), "jd": node("jd", jd="docker"), "missing": node("missing", jd="kafka"),
    })
    def record(identifier, canonical):
        return SimpleNamespace(embedding_id=identifier, occurrence_id=identifier, associated_skill_ids=[canonical])

    stage = SimpleNamespace(
        cv_skill_embeddings=[record("shared", "postgresql"), record("cv", "kubernetes")],
        jd_skill_embeddings=[record("shared", "postgresql"), record("jd", "docker"), record("missing", "kafka")],
        similarity_matrices={output.MATRIX_KEY: SimpleNamespace(
            source_ids=["shared", "cv"], target_ids=["shared", "jd", "missing"],
            raw_matrix=[[0.8, 0.1, 0.1], [0.2, 0.9, 0.2]], matrix=[],
        )},
    )
    return graph, stage


@pytest.mark.parametrize("threshold", [0, 0.4, 0.7, 0.9])
@pytest.mark.parametrize("gnn_score", [None, 0.3, 0.8])
def test_lean_matching_preserves_rows_identity_and_full_diagnostics(matching_case, threshold, gnn_score):
    graph, stage = matching_case
    kwargs = {"per_skill_similarities": [{
        "jd_canonical_id": "docker", "matched_cv_canonical_id": "kubernetes", "similarity": gnn_score,
        "relation_type": "cv_supersedes_jd", "raw_sbert_cosine": 0.9,
    }]} if gnn_score is not None else {}
    args = (graph, stage, ["postgresql", "docker", "kafka"], threshold)
    rows, diagnostics = output.build_skill_gap(*args, **kwargs)
    lean, identities = output._build_skill_gap(*args, include_diagnostics=False, **kwargs)
    assert lean == rows
    assert identities == [{key: item[key] for key in ("jd_skill_id", "match_type")} for item in diagnostics]
    assert diagnostics[0]["match_type"] == "verified_identity"
    assert all("threshold" in item and "semantic_relation_category" in item for item in diagnostics)


@pytest.mark.parametrize("include_details", [False, True])
@pytest.mark.parametrize("has_document", [False, True])
@pytest.mark.parametrize("has_summary", [False, True])
def test_mapper_keeps_missing_documents_summary_precedence_and_nullable_lists(include_details, has_document, has_summary):
    document = SimpleNamespace(raw_text="Java CV", filename="", text_sha256="", explicit=None, validation=None)
    summary = SimpleNamespace(cv_explicit_count=7, cv_implicit_count=3, jd_explicit_count=5, jd_implicit_count=2,
                              total_unique_skills=99, duplicate_count=8) if has_summary else None
    response = SimpleNamespace(cv=document if has_document else None, jd=None, summary=summary)
    cv_text, jd_text, metadata = PipelineResponseMapper.document_summary(
        response, cv_filename="candidate.pdf", jd_filename="job.txt", cv_extension=".pdf", jd_extension=".txt",
    )
    details = PipelineResponseMapper.extraction_summary(response, include_details=include_details)
    assert cv_text == ("Java CV" if has_document else "") and jd_text == ""
    assert metadata.cv.filename == "candidate.pdf" and metadata.cv.file_type == "pdf"
    assert metadata.jd.filename == "job.txt" and metadata.jd.character_count == 0
    assert details.cv.explicit_count == (7 if has_summary else 0)
    assert details.jd.implicit_count == (2 if has_summary else 0)
    assert details.total_unique_skills == (99 if has_summary else 0)
    assert details.cv.explicit_skills is None and details.jd.accepted_implicit_skills is None


def test_active_report_skips_hidden_recommendations_but_preserves_evidence_validation(monkeypatch):
    from adaptive_questioning.evidence import reporting
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow
    from tests_adaptive_questioning.test_evidence_workflow import ScriptedProvider, answer, skill, start

    engine = EvidenceWorkflow(ScriptedProvider(), clock=lambda: datetime(2026, 12, 15, tzinfo=timezone.utc))
    try:
        current = answer(engine, start(engine, skills=[skill("postgresql"), skill("java")]).snapshot).snapshot
        assert not current.is_finished
        original = current.model_dump(mode="json")
        recommendations = Mock(wraps=reporting._study_recommendations)
        monkeypatch.setattr(reporting, "_study_recommendations", recommendations)
        projected = reporting.report(current)
        recommendations.assert_not_called()
        assert current.model_dump(mode="json") == original
        assert all(not item.strengths and not item.weaknesses and not item.study_recommendations for item in projected.objectives)
        assert all(not evidence.rationale for item in projected.objectives for evidence in item.evidence)
        state = next(item for item in current.objectives.values() if item.evidence_history)
        complete = reporting.objective_report(state, current.policy)
        assert complete.evidence[0].rationale
        recommendations.assert_called_once()
        state.evidence_history[0].rationale = "x"
        with pytest.raises(ValidationError, match="rationale"):
            reporting.report(current)
    finally:
        engine.close()
