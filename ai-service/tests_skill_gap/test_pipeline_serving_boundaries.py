"""Regression checks for inference dependencies and unchanged compact prompts/output."""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import dspy
import pytest


def test_core_keeps_lazy_singleton_export_after_direct_submodule_import(monkeypatch):
    import matching_cv.app.core as core
    from types import ModuleType

    module = ModuleType("matching_cv.app.core.model_loader")
    singleton = module.model_loader = object()
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(core, "model_loader", module, raising=False)
    from matching_cv.app.core import model_loader

    assert model_loader is singleton
    assert core.model_loader is singleton


def test_inference_loads_checked_artifacts_without_training_or_graph_imports():
    code = """
import sys
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.artifacts import DEFAULT_COMPILED_DIR, load_all_compiled_modules
from skill_gap.adapters.llm_client import DSPyLLMClient
from matching_cv.app.services.pipeline_response_mapper import PipelineResponseMapper
from matching_cv.app.services.standardized_output_builder import build_proficiency_side
from matching_cv.app.services.dspy_explicit_skill_service import DSPyExplicitSkillService
assert len(load_all_compiled_modules(DEFAULT_COMPILED_DIR)) == 5
assert DSPyLLMClient().is_compiled
service = DSPyExplicitSkillService()
assert service._load_compact_module().extract.demos
assert service._load_module().extract.demos
unexpected = [name for name in sys.modules if (
    name.startswith('adaptive_questioning.optimization.')
    or name in {
        'skill_gap.dspy_modules.compiler', 'skill_gap.dspy_modules.dataset', 'skill_gap.dspy_modules.metrics',
        'matching_cv.dspy_modules.compiler', 'matching_cv.dspy_modules.dataset', 'matching_cv.dspy_modules.metrics',
        'matching_cv.app.services.graph_builder', 'matching_cv.app.services.unified_skill_service',
        'matching_cv.app.core.model_loader', 'torch', 'sentence_transformers',
        'matching_cv.research.paper_aligned_gnn.graph_builder',
    }
)]
assert not unexpected, unexpected
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("adapter", [dspy.ChatAdapter, dspy.JSONAdapter])
def test_frozen_compact_extractor_preserves_state_prompt_and_hash(adapter):
    from matching_cv.app.services.dspy_explicit_skill_service import DSPyExplicitSkillService
    from matching_cv.dspy_modules.artifacts import load_compact_module
    from matching_cv.dspy_modules.compiler import compile_compact_labeled_few_shot

    frozen, seeded = load_compact_module(), compile_compact_labeled_few_shot()
    assert DSPyExplicitSkillService._hash_module(frozen) == DSPyExplicitSkillService._hash_module(seeded)
    inputs = {"document_type": "JD", "document_text": "Yêu cầu Java 17, SQL và thiết kế API. Ưu tiên Docker."}
    assert adapter().format(frozen.extract.signature, frozen.extract.demos, inputs) == adapter().format(
        seeded.extract.signature, seeded.extract.demos, inputs,
    )


@pytest.mark.parametrize("tamper", ["version", "contract_fingerprint", "sha256", "file"])
def test_compact_loader_rejects_changed_contract_or_artifact(tmp_path, tamper):
    from matching_cv.dspy_modules.artifacts import load_compact_module
    from matching_cv.dspy_modules.compiler import compile_compact_labeled_few_shot, save_compact_compiled

    path = save_compact_compiled(compile_compact_labeled_few_shot(), tmp_path / "compact.json")
    manifest_path = path.with_suffix(".manifest.json")
    if tamper == "file":
        path.write_text("{}", encoding="utf-8")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest[tamper] = "changed"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        load_compact_module(path)


@pytest.mark.parametrize("retained_occurrences", [None, {"java", "supported", "unsupported", "fabricated"}])
def test_optional_diagnostics_preserve_retention_grounding_and_confidence(monkeypatch, retained_occurrences):
    from matching_cv.app.services import standardized_output_builder as output

    text = "Built Java APIs and configured Redis TTL."
    records = [
        ("java", "explicit", text),
        ("supported", "implicit", text),
        ("unsupported", "implicit", "Managed Kafka clusters not present in the source."),
        ("fabricated", "explicit", "Built SQL pipelines not present in the source."),
        ("excluded", "explicit", text),
    ]
    active = [
        SimpleNamespace(
            skill_id=key, display_name=key, occurrence_id=key, extraction_type=kind, confidence=0.8,
            raw_skill={"evidences": [{"sentence": quote, "inferred_from_raw": quote}]},
        ) for key, kind, quote in records
    ]
    monkeypatch.setattr(output.ExtractionDataAdapter, "extract_active_skills", lambda *a, **k: SimpleNamespace(active_skills=active))
    retained = {key for key, _, _ in records if key != "excluded"}
    args = (object(), text, "CV", "test", retained_occurrences, retained)
    regular, diagnostics = output.build_proficiency_side(*args)
    lean, omitted = output.build_proficiency_side(*args, include_diagnostics=False)
    assert lean == regular
    assert omitted == {}
    assert diagnostics["dropped_unverified_spans"] == 2
    assert diagnostics["dropped_unsupported_implicit_skills"] == ["unsupported"]
    assert {skill.skill_id for skill in lean} == {"java", "supported", "fabricated"}
    assert next(skill for skill in lean if skill.skill_id == "fabricated").evidence_spans == []


def test_native_output_omits_diagnostics_without_changing_skill_input(monkeypatch):
    from matching_cv.app.schemas.module1 import Module1Output
    from matching_cv.app.services import standardized_output_builder as output
    from skill_gap.domain.models import ExtractedCVSkill, ExtractedJDSkill, MatchResult

    cv = output.ProficiencySkill(skill_id="java", type="explicit", evidence_spans=["Java APIs"])
    jd = output.ProficiencySkill(skill_id="java", type="explicit", w_j=0.8, evidence_spans=["Java"])
    document = SimpleNamespace(explicit=SimpleNamespace(skills=[]), _strict_requirement_group_ids=set())
    context = output.PublicOutputContext("Java APIs", "Java", SimpleNamespace(cv=document, jd=document), None)
    calls = []
    monkeypatch.setattr(output, "_extract_output_skills", lambda ctx, **kw: (calls.append(kw) or ([cv], [jd], {}, {})))
    monkeypatch.setattr(output, "_build_skill_gap", lambda *a, **kw: ([], []))
    monkeypatch.setattr(output, "apply_resume_evidence", lambda text, cvs, jds, matches: (cvs, matches))
    result = output.build_module1_output(context)
    assert calls == [{"include_diagnostics": False, "_importance": None}]
    assert result == Module1Output(
        matcher_source="MATCHING_CV",
        cv_skills=[ExtractedCVSkill(skill_id="java", skill_name=None, type="explicit", confidence=None, evidence_spans=["Java APIs"])],
        jd_skills=[ExtractedJDSkill(skill_id="java", skill_name=None, type="explicit", confidence=None, evidence_spans=["Java"])],
        match_results=[MatchResult(jd_skill_id="java", matched_cv_skill_id="none", w_j=0.8, soft_match=0, verified_equivalent=False)],
    )
