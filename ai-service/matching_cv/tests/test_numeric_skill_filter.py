"""Tests for numeric skill filtering, technical token preservation, and cache invalidation."""
import pytest
from matching_cv.app.schemas.skill_extraction import Evidence, ExtractedSkill, ExtractionResult, ExtractionStats
from matching_cv.app.schemas.unified_skill_extraction import DocumentUnifiedResult
from matching_cv.app.core.config import settings
from matching_cv.app.services.unified_skill_service import unified_skill_service
from matching_cv.app.services.extraction_adapter import ExtractionDataAdapter


def create_dummy_doc_with_skills(skill_ids: list[str]) -> DocumentUnifiedResult:
    """Helper to create a DocumentUnifiedResult with specific explicit skill IDs."""
    skills = [
        ExtractedSkill(
            skill_id=s_id,
            surface_forms=[s_id.replace("-", " ")],
            category="Technology/Tool",
            type="explicit",
            evidences=[
                Evidence(
                    surface_form=s_id.replace("-", " "),
                    sentence=f"Experienced in {s_id.replace('-', ' ')} daily.",
                )
            ],
        )
        for s_id in skill_ids
    ]
    explicit = ExtractionResult(
        document_type="CV",
        skills=skills,
        text_sha256="dummy_sha256",
        stats=ExtractionStats(
            total_mentions=len(skills),
            unique_skills=len(skills),
            unresolved_evidences=len(skills),
            unresolved_mentions=len(skills),
            invalid_kind_mentions=len(skills),
        ),
    )
    return DocumentUnifiedResult(
        document_type="CV",
        text_sha256="dummy_sha256",
        explicit=explicit,
    )


def test_pure_numeric_tokens_excluded():
    """Verify that standalone pure numeric tokens are filtered from active skills."""
    anomalous_tokens = ["2000", "2007", "2010", "2013", "1999", "100", "42"]
    doc = create_dummy_doc_with_skills(anomalous_tokens)
    res = ExtractionDataAdapter.extract_active_skills(doc)
    active_ids = [s.skill_id for s in res.active_skills]
    for token in anomalous_tokens:
        assert token not in active_ids, f"Pure numeric token {token} was not excluded!"
    assert len(res.active_skills) == 0


def test_legitimate_versioned_and_symbol_skills_preserved():
    """Verify that legitimate technical competencies with numbers/symbols are strictly preserved."""
    legitimate_skills = [
        "windows-server-2019",
        "python-3-12",
        "iso-27001",
        "802-11ax",
        "c-sharp",
        "c-plus-plus",
        "dot-net",
        "3d-modeling",
        "h-264",
        "mp3",
        "b2b",
        "w3c",
        "k8s",
        "x86",
        "windows-98",
    ]
    doc = create_dummy_doc_with_skills(legitimate_skills)
    res = ExtractionDataAdapter.extract_active_skills(doc)
    active_ids = [s.skill_id for s in res.active_skills]
    for skill in legitimate_skills:
        assert skill in active_ids, f"Legitimate skill {skill} was mistakenly excluded!"
    assert len(res.active_skills) == len(legitimate_skills)


def test_mixed_domain_skill_filtering():
    """Verify mixed domain list correctly filters only purely numeric tokens."""
    mixed_input = [
        "python-3-12",       # Keep
        "2007",              # Exclude
        "iso-27001",         # Keep
        "2010",              # Exclude
        "c-plus-plus",       # Keep
        "2000",              # Exclude
        "windows-98",        # Keep
    ]
    doc = create_dummy_doc_with_skills(mixed_input)
    res = ExtractionDataAdapter.extract_active_skills(doc)
    active_ids = [s.skill_id for s in res.active_skills]
    expected_kept = ["python-3-12", "iso-27001", "c-plus-plus", "windows-98"]
    assert set(active_ids) == set(expected_kept)


@pytest.mark.parametrize("setting", [
    "MATCHING_CV_DSPY_EXPLICIT_ENABLED", "MATCHING_CV_DSPY_COMPACT_MODE", "ROUTE_DOMAIN_TO_SKILLS",
])
def test_document_cache_separates_extractor_and_policy_changes(monkeypatch, setting):
    key = unified_skill_service._build_doc_cache_key
    args = dict(text_sha256="abc123hash", document_type="CV", implicit_enabled=True)
    first = key(**args)
    assert first == key(**args)
    for field, value in [("text_sha256", "different"), ("document_type", "JD"), ("implicit_enabled", False)]:
        assert key(**{**args, field: value}) != first
    monkeypatch.setattr(settings, setting, not getattr(settings, setting))
    assert key(**args) != first


def test_graph_model_cache_invalidates_when_checkpoint_is_replaced(tmp_path):
    from matching_cv.app.services.gnn_inference_service import GNNInferenceService

    model = GNNInferenceService()
    artifact = tmp_path / "checkpoint.pt"
    artifact.write_bytes(b"v1")
    first = model._get_cached_file_sha256(str(artifact))
    assert model._get_cached_file_sha256(str(artifact)) == first
    artifact.write_bytes(b"new model")
    assert model._get_cached_file_sha256(str(artifact)) != first
