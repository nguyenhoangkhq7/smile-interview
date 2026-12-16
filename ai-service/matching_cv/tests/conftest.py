"""Offline matching regression inputs. Build outputs with the real embedding and graph stages."""
import hashlib
import json
from pathlib import Path

import pytest

from matching_cv.app.container import pipeline_orchestrator
from matching_cv.app.schemas.implicit_skill_extraction import (
    ImplicitEvidence, ImplicitEvidenceSnippet, ImplicitExtractedSkill, ImplicitExtractionResult,
)
from matching_cv.app.schemas.unified_skill_extraction import (
    DocumentUnifiedResult, DocumentValidationResult, UnifiedExtractFileResponse,
)
from matching_cv.app.services.document_parser import document_parser_service
from matching_cv.app.services.skill_postprocessor import skill_postprocessor
from matching_cv.app.services.standardized_output_builder import PublicOutputContext, build_standardized_output
from matching_cv.research.paper_aligned_gnn.graph_builder import PaperAlignedGraphBuilder
from matching_cv.research.paper_aligned_gnn.schemas import PaperAlignedGraphConfig

FIXTURES = Path(__file__).parent / "fixtures"


def backend_document(side, raw):
    path = FIXTURES / f"01_Backend_{side}.pdf"
    text, _ = document_parser_service.extract_text_from_pdf(path.read_bytes())
    text = document_parser_service.clean_extracted_text(text)
    explicit = skill_postprocessor.process_extraction(
        raw_result=raw, text=text, filename=path.name, document_type=side,
    )
    return DocumentUnifiedResult(document_type=side, raw_text=text, explicit=explicit)


def implicit_claim(doc, label, evidence_skill, confidence):
    """Controlled uncalibrated model inputs, anchored to the PDF's explicit evidence."""
    source = next(skill for skill in doc.explicit.skills if skill.skill_id == evidence_skill).evidences[0]
    quote = doc.raw_text[source.start:source.end]
    assert quote.split() == source.sentence.split()
    return ImplicitExtractedSkill(
        skill_id=skill_postprocessor.slugify_skill(label), label=label, category="Engineering Practice",
        evidences=[ImplicitEvidence(
            inferred_from_raw=quote, reasoning=label, llm_confidence_raw=confidence,
            snippets=[ImplicitEvidenceSnippet(text=quote, start=source.start, end=source.end, verbatim_ok=True)],
        )],
    )


def backend_pair():
    raw = json.loads((FIXTURES / "01_Backend_llm_raw.json").read_text(encoding="utf-8"))
    cv = backend_document("CV", raw["cv"])
    claims = [
        implicit_claim(cv, "System Decoupling", "kafka-based-event-pipeline", 0.92),
        implicit_claim(cv, "Legacy Modernization", "zero-downtime-cutover", 0.88),
    ]
    cv.implicit = ImplicitExtractionResult(
        document_type="CV", skills=claims, stats={"total_inferences": len(claims), "unique_skills": len(claims)},
    )
    cv.validation = DocumentValidationResult(status="completed", accepted_implicit_skills=claims)
    return UnifiedExtractFileResponse(
        run_id="backend", status="completed", cv=cv, jd=backend_document("JD", raw["jd"]),
    )


def frontend_pair():
    pair = UnifiedExtractFileResponse.model_validate_json((FIXTURES / "02_Frontend_run.json").read_bytes())
    for doc in (pair.cv, pair.jd):
        doc.raw_text = source_excerpts(doc)
        doc.text_sha256 = hashlib.sha256(doc.raw_text.encode("utf-8")).hexdigest()
    return pair


@pytest.fixture
def grounded_frontend():
    return frontend_pair()


def source_excerpts(doc):
    # The frontend recording has explicit excerpts but no PDF. Never ground a claim on its own inference.
    spans = {(ev.start, ev.end, ev.sentence) for skill in doc.explicit.skills
             for ev in skill.evidences if ev.offset_resolved}
    parts = []
    cursor = 0
    for start, end, sentence in sorted(spans):
        assert start >= cursor and end - start == len(sentence)
        parts.extend(("\n" * (start - cursor), sentence))
        cursor = end
    return "".join(parts)


def build_context(pair):
    # Skill-only embeddings use extracted labels, without re-parsing the documents.
    semantic = pipeline_orchestrator.semantic_stage.execute(
        unified_response=pair, cv_text=None, jd_text=None, top_k=5, encode_evidences_and_requirements=False,
    ).response
    builder = PaperAlignedGraphBuilder(PaperAlignedGraphConfig(enable_skill_dependencies=False))
    graph, report = builder.build_graph(unified_response=pair, stage3_response=semantic)
    assert report.is_valid, report.errors
    return PublicOutputContext(
        cv_text=pair.cv.raw_text, jd_text=pair.jd.raw_text, unified_response=pair,
        graph_data=graph, stage3_response=semantic, matching_status="MODEL_NOT_TRAINED", run_id=pair.run_id,
    )


@pytest.fixture(scope="session")
def backend_context():
    return build_context(backend_pair())


@pytest.fixture(scope="session")
def backend_output(backend_context):
    return build_standardized_output(backend_context)


@pytest.fixture
def real_standardized_json(backend_output):
    return backend_output.public.model_dump(mode="json")


@pytest.fixture
def real_internal_data(backend_output):
    return backend_output.internal


@pytest.fixture(scope="session")
def frontend_context():
    return build_context(frontend_pair())


@pytest.fixture
def replay_frontend():
    # Build a fresh output so a network guard in the caller also covers fixture setup.
    return lambda: build_standardized_output(build_context(frontend_pair()))


@pytest.fixture(scope="session")
def frontend_output(frontend_context):
    return build_standardized_output(frontend_context)


@pytest.fixture
def frontend_public(frontend_output):
    return frontend_output.public.model_dump(mode="json")


@pytest.fixture
def frontend_internal(frontend_output):
    return frontend_output.internal


@pytest.fixture
def frontend_graph(frontend_context):
    graph = frontend_context.graph_data
    nodes = [dict(node.model_dump(), merge_reason=node.merge_decision.merge_reason)
             for node in graph.skill_nodes.values()]
    return {
        "nodes": nodes,
        "total_nodes": len(nodes),
        "total_edges": len(graph.edges),
        "skill_skill_edges": sum(e.source_id in graph.skill_nodes and e.target_id in graph.skill_nodes
                                 for e in graph.edges),
        **{f"{kind}_count": sum(n["membership"] == kind for n in nodes)
           for kind in ("shared", "resume_only", "job_only")},
    }
