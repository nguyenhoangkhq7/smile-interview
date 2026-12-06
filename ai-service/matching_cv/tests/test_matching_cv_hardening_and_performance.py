"""Comprehensive regression tests for matching_cv accuracy, performance, concurrency, and stability fixes."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from matching_cv.app.api.v1.endpoints.unified import compute_product_matching_score
from matching_cv.app.core.config import settings
from matching_cv.app.eligibility.models import GPA, Grade, Observations
from matching_cv.app.eligibility.service import group_evidence
from matching_cv.app.schemas.semantic_reasoning import (
    BatchSkillPairReasoningRequest,
    SkillPairReasoningInput,
)
from matching_cv.app.schemas.semantic_representation import (
    EmbeddingRecord,
    SemanticRepresentationResponse,
    SimilarityMatrix,
)
from matching_cv.app.schemas.skill_extraction import (
    Evidence,
    ExtractedSkill,
    ExtractionResult,
    ExtractionStats,
)
from matching_cv.app.schemas.unified_skill_extraction import (
    DocumentUnifiedResult,
    DocumentValidationResult,
    UnifiedExtractFileResponse,
)
from matching_cv.app.services.implicit_evidence_verifier import ImplicitEvidenceVerifier
from matching_cv.app.services.llm_service import is_reasoning_param_unsupported
from matching_cv.app.services.skill_reasoning_service import SkillReasoningService
from matching_cv.app.services.span_first_locator import (
    SpanFirstLocator,
    filter_grounded_mentions_by_context,
)
from matching_cv.app.services.standardized_output_builder import (
    PublicOutputContext,
    build_module1_output,
)
from matching_cv.app.services.unified_skill_service import UnifiedSkillService
from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill
from matching_cv.research.paper_aligned_gnn.graph_builder import PaperAlignedGraphBuilder
from matching_cv.research.paper_aligned_gnn.schemas import (
    PaperAlignedGraphConfig,
    PaperAlignedGraphData,
    PaperAlignedSkillNode,
)
from matching_cv.research.paper_aligned_gnn.skill_dependency_resolver import (
    resolve_directed_skill_relation,
)
from matching_cv.research.skill_importance.hardened_estimator import JSI4HardenedEstimator
from matching_cv.research.skill_importance.importance_service import JSI4ImportanceService
from matching_cv.research.skill_importance.job_title_extractor import JobTitleExtractor
from matching_cv.research.skill_importance.requirement_semantics_parser import (
    RequirementSemanticsParser,
)
from matching_cv.research.skill_importance.section_parser import JDSectionParser
from skill_gap.domain.enums import SemanticAlignment
from skill_gap.domain.models import MatchResult, SkillGapResult


class _CountingFakeSBERT:
    """Deterministic fake SBERT model counting encode invocations."""

    def __init__(self, dim: int = 16) -> None:
        self.dim = dim
        self.encode_calls: list[list[str]] = []

    def encode(self, texts, normalize_embeddings: bool = True, **kwargs):
        single = isinstance(texts, str)
        batch = [texts] if single else list(texts)
        self.encode_calls.append(batch)
        vecs = []
        for item in batch:
            rng = np.random.default_rng(abs(hash(item)) % (2**32))
            v = rng.standard_normal(self.dim).astype(np.float32)
            if normalize_embeddings:
                v = v / (np.linalg.norm(v) + 1e-12)
            vecs.append(v)
        return vecs[0] if single else np.stack(vecs, axis=0)


# ---------------------------------------------------------------------------
# 1. Parallel CV/JD extraction, LRU document cache & IMPLICIT_ENABLED_FOR_CV
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_parallel_cv_jd_extraction_lru_cache_and_implicit_disabled(monkeypatch):
    service = UnifiedSkillService()
    explicit_calls: list[tuple[str, float]] = []
    implicit_calls: list[str] = []

    async def fake_explicit(text: str, document_type: str):
        explicit_calls.append((document_type, time.perf_counter()))
        await asyncio.sleep(0.12)
        if document_type == "CV":
            return {
                "explicit_skills": [
                    {
                        "mention": "Python",
                        "kind": "skill",
                        "category": "Technology/Tool",
                        "source_sentence": "Built backend services with Python and FastAPI.",
                    }
                ]
            }
        return {
            "explicit_skills": [
                {
                    "mention": "Python",
                    "kind": "skill",
                    "category": "Technology/Tool",
                    "source_sentence": "Required: Strong experience with Python backend development.",
                }
            ]
        }

    async def fake_implicit(text: str, document_type: str, explicit_result=None):
        implicit_calls.append(document_type)
        return {"implicit_skills": []}

    monkeypatch.setattr(settings, "IMPLICIT_ENABLED_FOR_CV", False)
    monkeypatch.setattr(settings, "IMPLICIT_ENABLED_FOR_JD", False)
    monkeypatch.setattr(settings, "MATCHING_CV_DOC_CACHE_ENABLED", True)
    monkeypatch.setattr(
        "matching_cv.app.services.unified_skill_service.llm_service.extract_explicit_skills",
        fake_explicit,
    )
    monkeypatch.setattr(
        "matching_cv.app.services.unified_skill_service.llm_service.extract_implicit_skills",
        fake_implicit,
    )

    cv_text = "Experience\nBuilt backend services with Python and FastAPI in production."
    jd_text = "Requirements\nRequired: Strong experience with Python backend development."

    t0 = time.perf_counter()
    res1 = await service.extract_unified_from_texts(cv_text=cv_text, jd_text=jd_text)
    elapsed_first = time.perf_counter() - t0

    assert res1.status == "completed"
    assert len(explicit_calls) == 2
    assert implicit_calls == []  # CV implicit disabled by default
    # Parallel execution should be noticeably faster than 2 * 0.12s sequential
    assert elapsed_first < 0.22

    # Second call with identical texts must hit LRU cache without calling LLM again
    res2 = await service.extract_unified_from_texts(cv_text=cv_text, jd_text=jd_text)
    assert res2.status == "completed"
    assert len(explicit_calls) == 2
    assert res2.summary.timings_ms.get("cv_cache_hit") == 1.0
    assert res2.summary.timings_ms.get("jd_cache_hit") == 1.0

    # Changing model invalidates cache key
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "openai/gpt-4.1-mini")
    await service.extract_unified_from_texts(cv_text=cv_text, jd_text=jd_text)
    assert len(explicit_calls) == 4


# ---------------------------------------------------------------------------
# 2. Implicit verifier Unicode Vietnamese & empty stem fix
# ---------------------------------------------------------------------------
def test_implicit_evidence_verifier_preserves_vietnamese_and_rejects_empty_stems():
    stems = ImplicitEvidenceVerifier.extract_semantic_stems("Tối ưu truy vấn cơ sở dữ liệu")
    assert "tối" in stems
    assert "dữ" in stems
    assert "liệu" in stems
    assert "vấn" in stems

    # Purely punctuation / empty candidate must score 0.0 (not 1.0)
    ratio, overlap, missing = ImplicitEvidenceVerifier.evaluate_semantic_anchor("!!! ---", "Built APIs with Python")
    assert ratio == 0.0
    assert overlap == set()


# ---------------------------------------------------------------------------
# 3. SpanFirstLocator Unicode/symbols & negation/benefits filtering
# ---------------------------------------------------------------------------
def test_span_first_locator_handles_symbols_vietnamese_negation_and_benefits():
    text = (
        "Yêu cầu công việc\n"
        "- Thành thạo C++, C#, và .NET Core cho hệ thống tài chính.\n"
        "- Không yêu cầu kinh nghiệm PHP.\n"
        "- Có kinh nghiệm tối ưu truy vấn là lợi thế.\n"
        "Quyền lợi\n"
        "- Hỗ trợ học bổng Kubernetes và du lịch hàng năm.\n"
    )
    locator = SpanFirstLocator(doc_type="JD")

    for sym in ("C++", "C#", ".NET"):
        matches = locator.locate_mention(text, sym)
        valid = filter_grounded_mentions_by_context(matches, sym, doc_type="JD")
        assert len(valid) == 1
        assert sym in valid[0].sentence

    # Bare "C" must NOT match inside "C++" or "C#"
    c_matches = [m for m in locator.locate_mention(text, "C") if m.offset_resolved]
    assert all(m.surface_form == "C" and "C++" not in m.sentence[m.mention_start:m.mention_end + 2] for m in c_matches)

    # Negated JD skill ("Không yêu cầu kinh nghiệm PHP") must be filtered out
    php_valid = filter_grounded_mentions_by_context(locator.locate_mention(text, "PHP"), "PHP", doc_type="JD")
    assert php_valid == []

    # Vietnamese phrase must locate cleanly with Unicode boundaries
    vi_valid = filter_grounded_mentions_by_context(
        locator.locate_mention(text, "tối ưu truy vấn"), "tối ưu truy vấn", doc_type="JD"
    )
    assert len(vi_valid) == 1


# ---------------------------------------------------------------------------
# 4. JSI Vietnamese support, optional modality, cache key, batched SBERT, thread safety & non-503
# ---------------------------------------------------------------------------
def test_jsi_vietnamese_sections_title_optional_and_negation():
    jd_vi = (
        "Vị trí tuyển dụng: Kỹ sư Backend Senior (Java / Spring Boot)\n\n"
        "Mô tả công việc:\n"
        "- Thiết kế và phát triển hệ thống microservices với Java và Spring Boot.\n\n"
        "Yêu cầu công việc:\n"
        "- Bắt buộc thành thạo Java và PostgreSQL (tối thiểu 3 năm kinh nghiệm).\n"
        "- Kinh nghiệm Docker không bắt buộc.\n"
        "- Không yêu cầu kinh nghiệm PHP.\n\n"
        "Ưu tiên:\n"
        "- Ưu tiên ứng viên có kinh nghiệm Kubernetes.\n\n"
        "Quyền lợi:\n"
        "- Lương thưởng hấp dẫn.\n"
    )
    sections = JDSectionParser().parse_sections(jd_vi)
    sec_types = {s.section_type for s in sections}
    assert {"responsibilities", "requirements", "nice_to_have", "benefits"}.issubset(sec_types)

    title_res = JobTitleExtractor().extract_title(jd_vi)
    assert title_res.job_title is not None
    assert "Java" in title_res.job_title or "Backend" in title_res.job_title

    sem_parser = RequirementSemanticsParser()
    opt_en = sem_parser.parse_requirement("Docker", "Experience with Docker is optional.", section_type="requirements")
    assert opt_en.polarity == "POSITIVE"
    assert opt_en.modality == "OPTIONAL"
    assert opt_en.modality_weight == pytest.approx(0.40)

    opt_vi = sem_parser.parse_requirement("Docker", "Kinh nghiệm Docker không bắt buộc.", section_type="requirements")
    assert opt_vi.polarity == "POSITIVE"
    assert opt_vi.modality == "OPTIONAL"

    neg_vi = sem_parser.parse_requirement("PHP", "Không yêu cầu kinh nghiệm PHP.", section_type="requirements")
    assert neg_vi.polarity == "NEGATED"

    req_vi = sem_parser.parse_requirement("Java", "Bắt buộc thành thạo Java.", section_type="requirements")
    assert req_vi.polarity == "POSITIVE"
    assert req_vi.modality == "MUST_HAVE"


def test_jsi_cache_key_batched_encode_and_thread_safety():
    fake_sbert = _CountingFakeSBERT()
    estimator = JSI4HardenedEstimator()
    estimator.sbert = fake_sbert
    service = JSI4ImportanceService(estimator=estimator, enable_cache=True)

    jd_text = (
        "Senior Java Backend Engineer\n"
        "Requirements:\n"
        "- Must have 3+ years of Java and PostgreSQL.\n"
        "- Docker is optional.\n"
    )
    skills_a = [
        {"skill_id": "java", "surface_forms": ["Java"], "evidences": [{"sentence": "Must have 3+ years of Java and PostgreSQL."}]},
        {"skill_id": "postgresql", "surface_forms": ["PostgreSQL"], "evidences": [{"sentence": "Must have 3+ years of Java and PostgreSQL."}]},
        {"skill_id": "docker", "surface_forms": ["Docker"], "evidences": [{"sentence": "Docker is optional."}]},
    ]
    skills_b = [
        {"skill_id": "python", "surface_forms": ["Python"], "evidences": [{"sentence": "Must have 3+ years of Java and PostgreSQL."}]},
    ]

    # Cache key must distinguish different skill sets using skill_id
    key_a = service._compute_cache_key(jd_text, skills_a, [], None)
    key_b = service._compute_cache_key(jd_text, skills_b, [], None)
    assert key_a != key_b

    # Batched SBERT: estimator should encode all unique JD texts in a single batch call (<= 1 encode call)
    resp = service.estimate_jd_importance(jd_text=jd_text, explicit_skills=skills_a)
    assert resp.status == "SUCCESS"
    assert len(fake_sbert.encode_calls) == 1
    by_id = {r.canonical_skill_id: r for r in resp.importance_records}
    assert "docker" in by_id  # Optional is POSITIVE, not NEGATED/excluded
    assert by_id["java"].importance_weight > by_id["docker"].importance_weight

    # Thread-safety check: concurrent estimations on distinct JDs must not cross-contaminate titles
    service_nocache = JSI4ImportanceService(estimator=estimator, enable_cache=False)
    jd_py = "Principal Python Engineer\nRequirements:\n- Must have 5+ years Python.\n"
    skills_py = [{"skill_id": "python", "surface_forms": ["Python"], "evidences": [{"sentence": "Must have 5+ years Python."}]}]

    def _run_one(idx: int):
        if idx % 2 == 0:
            return service_nocache.estimate_jd_importance(jd_text=jd_text, explicit_skills=skills_a)
        return service_nocache.estimate_jd_importance(jd_text=jd_py, explicit_skills=skills_py)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_run_one, range(8)))
    for idx, r in enumerate(results):
        if idx % 2 == 0:
            assert "Java" in (r.jd_title or "")
        else:
            assert "Python" in (r.jd_title or "")


def _grounded_ev(surface_form: str, sentence: str, text: str) -> Evidence:
    s_start = text.index(sentence)
    s_end = s_start + len(sentence)
    m_start = text.index(surface_form, s_start, s_end)
    m_end = m_start + len(surface_form)
    return Evidence(
        surface_form=surface_form,
        kind="skill",
        sentence=sentence,
        start=s_start,
        end=s_end,
        mention_start=m_start,
        mention_end=m_end,
        offset_resolved=True,
        verbatim_ok=True,
    )


def test_jsi_excluded_records_do_not_trigger_503_in_module1_output():
    cv_text = "Experience\nBuilt backend APIs using Java and Spring Boot."
    jd_text = "Requirements\nMust know Java for web applications. PHP is not required."

    cv_doc = DocumentUnifiedResult(
        filename="cv.txt",
        document_type="CV",
        raw_text=cv_text,
        explicit=ExtractionResult(
            filename="cv.txt",
            document_type="CV",
            stats=ExtractionStats(total_mentions=1, unique_skills=1),
            skills=[
                ExtractedSkill(
                    skill_id="java",
                    surface_forms=["Java"],
                    kind="skill",
                    category="Technology/Tool",
                    evidences=[_grounded_ev("Java", "Built backend APIs using Java and Spring Boot.", cv_text)],
                )
            ],
        ),
        validation=DocumentValidationResult(),
    )
    jd_doc = DocumentUnifiedResult(
        filename="jd.txt",
        document_type="JD",
        raw_text=jd_text,
        explicit=ExtractionResult(
            filename="jd.txt",
            document_type="JD",
            stats=ExtractionStats(total_mentions=3, unique_skills=3),
            skills=[
                ExtractedSkill(
                    skill_id="java",
                    surface_forms=["Java"],
                    kind="skill",
                    category="Technology/Tool",
                    evidences=[_grounded_ev("Java", "Must know Java for web applications.", jd_text)],
                ),
                ExtractedSkill(
                    skill_id="web",
                    surface_forms=["web"],
                    kind="skill",
                    category="Technology/Tool",
                    evidences=[_grounded_ev("web", "Must know Java for web applications.", jd_text)],
                ),
                ExtractedSkill(
                    skill_id="php",
                    surface_forms=["PHP"],
                    kind="skill",
                    category="Technology/Tool",
                    evidences=[_grounded_ev("PHP", "PHP is not required.", jd_text)],
                ),
            ],
        ),
        validation=DocumentValidationResult(),
    )
    unified = UnifiedExtractFileResponse(run_id="r-non503", status="completed", cv=cv_doc, jd=jd_doc, cv_text=cv_text, jd_text=jd_text)

    jsi_payload = {
        "status": "SUCCESS",
        "estimator_version": "JSI4_V4",
        "records": [{"skill_id": "java", "skill_name": "Java", "weight": 0.92}],
        "excluded_records": [
            {"skill_id": "web", "skill_name": "web", "weight": 0.0, "polarity": "EXCLUDED"},
            {"skill_id": "php", "skill_name": "PHP", "weight": 0.0, "polarity": "NEGATED"},
        ],
    }

    builder = PaperAlignedGraphBuilder(PaperAlignedGraphConfig(embedding_dim=16))
    graph_data, integrity = builder.build_graph(
        unified_response=unified,
        stage3_response=None,
        skill_importance_output=jsi_payload,
    )
    assert integrity.is_valid
    jd_node_cids = {n.jd_canonical_id for n in graph_data.skill_nodes.values() if n.jd_canonical_id}
    assert jd_node_cids == {"java"}

    ctx = PublicOutputContext(
        run_id="r-non503",
        cv_text=cv_text,
        jd_text=jd_text,
        unified_response=unified,
        stage3_response=None,
        graph_data=graph_data,
        skill_importance_output=jsi_payload,
    )
    out = build_module1_output(ctx)
    assert [m.jd_skill_id for m in out.match_results] == ["java"]
    assert out.match_results[0].w_j == pytest.approx(0.92)


# ---------------------------------------------------------------------------
# 5. SBERT + GNN accuracy: confusable guard, bilingual aliases, expanded DAG
# ---------------------------------------------------------------------------
def test_bilingual_canonical_aliases_and_expanded_dag_direction():
    assert normalize_canonical_skill("Kiểm thử đơn vị") == "unit-tests"
    assert normalize_canonical_skill("Tối ưu truy vấn") == "query-optimization"
    assert normalize_canonical_skill("Học máy") == "machine-learning"
    assert normalize_canonical_skill("NextJS") == "next.js"
    assert normalize_canonical_skill("Fast API") == "fastapi"

    # Superseding skills get cv_supersedes_jd, reverse gets cv_is_prerequisite_only
    assert resolve_directed_skill_relation("python", "fastapi")[0] == "cv_supersedes_jd"
    assert resolve_directed_skill_relation("fastapi", "python")[0] == "cv_is_prerequisite_only"
    assert resolve_directed_skill_relation("dart", "flutter")[0] == "cv_supersedes_jd"
    assert resolve_directed_skill_relation("kubernetes", "helm")[0] == "cv_supersedes_jd"


def test_confusable_distinct_skills_blocked_in_module1_output():
    cv_text = "Experience\nBuilt frontend apps with JavaScript, Redux, and Next.js."
    jd_text = "Requirements\nRequired: Java, Redis, and NestJS backend engineering."

    cv_doc = DocumentUnifiedResult(
        filename="cv.txt",
        document_type="CV",
        raw_text=cv_text,
        explicit=ExtractionResult(
            filename="cv.txt",
            document_type="CV",
            stats=ExtractionStats(total_mentions=3, unique_skills=3),
            skills=[
                ExtractedSkill(skill_id="javascript", surface_forms=["JavaScript"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("JavaScript", "Built frontend apps with JavaScript, Redux, and Next.js.", cv_text)]),
                ExtractedSkill(skill_id="redux", surface_forms=["Redux"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("Redux", "Built frontend apps with JavaScript, Redux, and Next.js.", cv_text)]),
                ExtractedSkill(skill_id="next.js", surface_forms=["Next.js"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("Next.js", "Built frontend apps with JavaScript, Redux, and Next.js.", cv_text)]),
            ],
        ),
        validation=DocumentValidationResult(),
    )
    jd_doc = DocumentUnifiedResult(
        filename="jd.txt",
        document_type="JD",
        raw_text=jd_text,
        explicit=ExtractionResult(
            filename="jd.txt",
            document_type="JD",
            stats=ExtractionStats(total_mentions=3, unique_skills=3),
            skills=[
                ExtractedSkill(skill_id="java", surface_forms=["Java"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("Java", "Required: Java, Redis, and NestJS backend engineering.", jd_text)]),
                ExtractedSkill(skill_id="redis", surface_forms=["Redis"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("Redis", "Required: Java, Redis, and NestJS backend engineering.", jd_text)]),
                ExtractedSkill(skill_id="nestjs", surface_forms=["NestJS"], kind="skill", category="Technology/Tool", evidences=[_grounded_ev("NestJS", "Required: Java, Redis, and NestJS backend engineering.", jd_text)]),
            ],
        ),
        validation=DocumentValidationResult(),
    )
    unified = UnifiedExtractFileResponse(run_id="r-conf", status="completed", cv=cv_doc, jd=jd_doc, cv_text=cv_text, jd_text=jd_text)

    cv_recs = [
        EmbeddingRecord(occurrence_id=f"cv_{sid}", vector_id=f"v_{sid}", embedding_id=f"cv_{sid}", document_type="CV", source_identifier="cv", target_type="skill", source_text=sid, associated_skill_ids=[sid], associated_skill_names=[sid], model_id="m", construction_strategy="skill_name", text_hash=sid)
        for sid in ("javascript", "redux", "next.js")
    ]
    jd_recs = [
        EmbeddingRecord(occurrence_id=f"jd_{sid}", vector_id=f"v_{sid}", embedding_id=f"jd_{sid}", document_type="JD", source_identifier="jd", target_type="skill", source_text=sid, associated_skill_ids=[sid], associated_skill_names=[sid], model_id="m", construction_strategy="skill_name", text_hash=sid)
        for sid in ("java", "redis", "nestjs")
    ]
    # Simulate adversarial high SBERT cosine on confusable traps
    mat = SimilarityMatrix(
        source_ids=[r.embedding_id for r in cv_recs],
        target_ids=[r.embedding_id for r in jd_recs],
        source_labels=["javascript", "redux", "next.js"],
        target_labels=["java", "redis", "nestjs"],
        matrix=[[0.88, 0.20, 0.20], [0.20, 0.85, 0.20], [0.20, 0.20, 0.84]],
        raw_matrix=[[0.88, 0.20, 0.20], [0.20, 0.85, 0.20], [0.20, 0.20, 0.84]],
    )
    stage3 = SemanticRepresentationResponse(
        run_id="r-conf",
        model_id="m",
        device="cpu",
        cv_skill_embeddings=cv_recs,
        jd_skill_embeddings=jd_recs,
        similarity_matrices={"cv_entities_vs_jd_entities": mat},
    )
    jsi_payload = {
        "status": "SUCCESS",
        "records": [
            {"skill_id": "java", "weight": 0.9},
            {"skill_id": "redis", "weight": 0.8},
            {"skill_id": "nestjs", "weight": 0.7},
        ],
    }
    builder = PaperAlignedGraphBuilder(PaperAlignedGraphConfig(embedding_dim=16))
    graph_data, integrity = builder.build_graph(
        unified_response=unified,
        stage3_response=stage3,
        skill_importance_output=jsi_payload,
    )
    assert integrity.is_valid

    ctx = PublicOutputContext(
        run_id="r-conf",
        cv_text=cv_text,
        jd_text=jd_text,
        unified_response=unified,
        stage3_response=stage3,
        graph_data=graph_data,
        skill_importance_output=jsi_payload,
    )
    out = build_module1_output(ctx)
    matches = {m.jd_skill_id: m for m in out.match_results}
    for jd_id in ("java", "redis", "nestjs"):
        assert matches[jd_id].matched_cv_skill_id == "none"
        assert matches[jd_id].soft_match == 0.0


# ---------------------------------------------------------------------------
# 6. Eligibility salvage, narrow reasoning retry, Stage 4 batching & product score
# ---------------------------------------------------------------------------
def test_eligibility_group_evidence_salvages_valid_grounded_records():
    cv_text = "Bachelor of Science in Computer Science (GPA 3.7/4.0)."
    conditions = {
        "C1": GPA(type="gpa", priority="required", quote="GPA >= 3.0/4.0", operator=">=", value=3.0, scale=4.0)
    }
    obs = Observations(
        records=[
            Grade(condition_id="C1", type="gpa", quote="GPA 3.7/4.0", value=3.7, scale=4.0),
            Grade(condition_id="C1", type="gpa", quote="Hallucinated quote not in CV", value=3.9, scale=4.0),
        ]
    )
    records, invalid = group_evidence(obs, conditions, cv_text)
    assert len(records["C1"]) == 1
    assert "C1" not in invalid


def test_is_reasoning_param_unsupported_only_triggers_on_400_422_param_errors():
    class _Err(Exception):
        def __init__(self, status_code, msg):
            super().__init__(msg)
            self.status_code = status_code

    assert is_reasoning_param_unsupported(_Err(400, "Unknown parameter: reasoning")) is True
    assert is_reasoning_param_unsupported(_Err(422, "extra_body unsupported")) is True
    assert is_reasoning_param_unsupported(_Err(429, "Rate limit exceeded")) is False
    assert is_reasoning_param_unsupported(_Err(500, "Internal error reasoning")) is False
    assert is_reasoning_param_unsupported(TimeoutError("timed out")) is False


@pytest.mark.asyncio
async def test_stage4_reason_batch_multi_pair_chunking():
    service = SkillReasoningService()
    mock_client = MagicMock()
    payload = {
        "results": [
            {
                "index": 0,
                "identity": "distinct",
                "relationship": "prerequisite",
                "direction": "a_to_b",
                "reasoning_summary": "Docker is foundational for Kubernetes orchestration.",
                "evidence_basis": "model_knowledge",
            },
            {
                "index": 1,
                "identity": "distinct",
                "relationship": "alternative",
                "direction": "bidirectional",
                "reasoning_summary": "PostgreSQL and MySQL are relational database alternatives.",
                "evidence_basis": "model_knowledge",
            },
        ]
    }
    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
    )
    mock_client.chat.completions.create = AsyncMock(return_value=mock_resp)

    req = BatchSkillPairReasoningRequest(
        pairs=[
            SkillPairReasoningInput(skill_a_id="docker", skill_a_name="Docker", skill_b_id="k8s", skill_b_name="Kubernetes"),
            SkillPairReasoningInput(skill_a_id="pg", skill_a_name="PostgreSQL", skill_b_id="mysql", skill_b_name="MySQL"),
        ]
    )
    res = await service.reason_batch(req, client=mock_client, use_multi_pair_batching=True)
    # 2 distinct pairs evaluated in exactly 1 batched LLM call
    assert mock_client.chat.completions.create.await_count == 1
    assert len(res.results) == 2
    assert res.results[0].relationship == "prerequisite"
    assert res.results[1].relationship == "alternative"


def test_compute_product_matching_score_monotonic_and_bounded():
    matches = [
        MatchResult(jd_skill_id="java", w_j=0.8, matched_cv_skill_id="java", soft_match=1.0),
        MatchResult(jd_skill_id="postgresql", w_j=0.4, matched_cv_skill_id="mysql", soft_match=0.7),
        MatchResult(jd_skill_id="kubernetes", w_j=0.6, matched_cv_skill_id="none", soft_match=0.0),
    ]
    low_skills = [
        SkillGapResult(jd_skill_id="java", semantic_alignment=SemanticAlignment.MATCH, matched_cv_skill_id="java", is_substituted=False, gap_magnitude=0.5, priority=0.32, required_proficiency=4.0, candidate_proficiency=2.0, importance_weight=0.8),
        SkillGapResult(jd_skill_id="postgresql", semantic_alignment=SemanticAlignment.PARTIAL, matched_cv_skill_id="mysql", is_substituted=True, gap_magnitude=0.4, priority=0.1, required_proficiency=3.0, candidate_proficiency=3.0, importance_weight=0.4),
        SkillGapResult(jd_skill_id="kubernetes", semantic_alignment=SemanticAlignment.MISSING, matched_cv_skill_id=None, is_substituted=False, gap_magnitude=1.0, priority=0.36, required_proficiency=3.0, candidate_proficiency=1.0, importance_weight=0.6),
    ]
    high_skills = [
        low_skills[0].model_copy(update={"candidate_proficiency": 4.0, "gap_magnitude": 0.0}),
        low_skills[1],
        low_skills[2],
    ]
    perfect_skills = [
        low_skills[0].model_copy(update={"candidate_proficiency": 4.0, "gap_magnitude": 0.0}),
        low_skills[1].model_copy(update={"semantic_alignment": SemanticAlignment.MATCH, "is_substituted": False, "candidate_proficiency": 3.0}),
        low_skills[2].model_copy(update={"semantic_alignment": SemanticAlignment.MATCH, "matched_cv_skill_id": "kubernetes", "candidate_proficiency": 3.0, "gap_magnitude": 0.0}),
    ]

    s_low = compute_product_matching_score(low_skills, matches)
    s_high = compute_product_matching_score(high_skills, matches)
    s_unverified = compute_product_matching_score(perfect_skills, matches)
    exact_matches = [
        match.model_copy(update={
            "matched_cv_skill_id": match.jd_skill_id, "verified_equivalent": True, "soft_match": 1.0,
        })
        for match in matches
    ]
    s_perfect = compute_product_matching_score(perfect_skills, exact_matches)

    assert 0.0 <= s_low < s_high == s_unverified < s_perfect == 1.0
    assert compute_product_matching_score([], []) == 0.0


def test_span_first_locator_isolates_bullets_under_paragraph_break_and_keeps_pdf_wraps():
    jd = (
        "Vị trí tuyển dụng: Kỹ sư Backend\n\n"
        "Yêu cầu công việc\n"
        "- Bắt buộc thành thạo Java và Spring Boot.\n"
        "- Kinh nghiệm Docker không bắt buộc.\n"
        "- Không yêu cầu kinh nghiệm PHP.\n\n"
        "Quyền lợi\n"
        "- Hỗ trợ AWS.\n"
    )
    locator = SpanFirstLocator(doc_type="JD")
    java_spans = filter_grounded_mentions_by_context(locator.locate_mention(jd, "Java"), "Java", doc_type="JD")
    assert len(java_spans) == 1
    assert "Bắt buộc thành thạo Java và Spring Boot." in java_spans[0].sentence
    assert "Docker" not in java_spans[0].sentence
    assert "PHP" not in java_spans[0].sentence

    # Soft-wrapped PDF bullet must remain intact in a single sentence
    pdf_cv = (
        "Experience\n\n"
        "• Own the order-management microservice; reduced p95 API\n"
        "latency by 38% through query indexing and Redis caching.\n"
        "• Next bullet item.\n"
    )
    cv_loc = SpanFirstLocator(doc_type="CV")
    idx_spans = cv_loc.locate_mention(pdf_cv, "query indexing")
    assert len(idx_spans) == 1
    assert "reduced p95 API" in idx_spans[0].sentence
    assert "latency by 38%" in idx_spans[0].sentence
    assert "Next bullet" not in idx_spans[0].sentence

    # Single-newline PDF layout must not bleed across section headings or structured header lines
    compact_pdf = (
        "Minh Tran\n"
        "Backend Engineer (Java / Spring Boot)\n"
        "minh@email.com | HCMC\n"
        "SUMMARY\n"
        "Backend engineer with 4 years building Java microservices for e-commerce and\n"
        "fintech platforms.\n"
        "SKILLS\n"
        "• Testing & tooling: JUnit 5, Mockito, Git, Jenkins\n"
        "EXPERIENCE\n"
        "Backend Engineer — Vertex Commerce Jan 2023 – Present\n"
    )
    summary_java = [g for g in cv_loc.locate_mention(compact_pdf, "Java") if g.section == "summary"]
    assert len(summary_java) == 1
    assert summary_java[0].sentence.startswith("Backend engineer")
    assert "Minh Tran" not in summary_java[0].sentence
    assert "SUMMARY" not in summary_java[0].sentence

    header_java = [g for g in cv_loc.locate_mention(compact_pdf, "Java") if g.section == "header"]
    assert len(header_java) == 1
    assert header_java[0].sentence == "Backend Engineer (Java / Spring Boot)"

    jenkins_spans = cv_loc.locate_mention(compact_pdf, "Jenkins")
    assert len(jenkins_spans) == 1
    assert "EXPERIENCE" not in jenkins_spans[0].sentence
    assert "Vertex Commerce" not in jenkins_spans[0].sentence


def test_dag_containerized_deployment_and_data_modeling_links():
    assert resolve_directed_skill_relation("containerized-deployment", "docker")[0] == "cv_supersedes_jd"
    assert resolve_directed_skill_relation("containerized-deployment", "kubernetes")[0] == "cv_supersedes_jd"
    assert resolve_directed_skill_relation("data-modeling", "relational-database-design")[0] == "cv_supersedes_jd"


def test_eligibility_education_supports_or_majors_and_prefix_stripping():
    from matching_cv.app.eligibility.models import Education, Study
    from matching_cv.app.eligibility.rules import education

    cond = Education(
        type="education",
        priority="required",
        quote="Tốt nghiệp đại học chuyên ngành Công nghệ thông tin hoặc Khoa học máy tính",
        degree="Tốt nghiệp đại học chuyên ngành Công nghệ thông tin hoặc Khoa học máy tính",
        status="graduated",
    )
    matching_study = Study(
        condition_id="C1",
        type="education",
        quote="Cử nhân ngành Khoa học Máy tính (Đã tốt nghiệp)",
        degree="Cử nhân ngành Khoa học Máy tính",
        status="graduated",
    )
    other_study = Study(
        condition_id="C1",
        type="education",
        quote="Cử nhân ngành Kế toán (Đã tốt nghiệp)",
        degree="Cử nhân ngành Kế toán",
        status="graduated",
    )
    assert education(cond, [matching_study])[0] == "met"
    assert education(cond, [other_study])[0] == "insufficient_evidence"


def test_slugify_preserves_cpp_csharp_and_protects_ui_ux_and_merges_apis():
    from matching_cv.app.services.competency_granularity import normalize_inflectional_slug
    from matching_cv.app.services.implicit_skill_postprocessor import ImplicitSkillPostprocessor
    from matching_cv.app.services.skill_postprocessor import SkillPostprocessor

    assert SkillPostprocessor.slugify_skill("C++") == "cpp"
    assert SkillPostprocessor.slugify_skill("C#") == "c-sharp"
    assert SkillPostprocessor.slugify_skill("C") == "c"
    assert SkillPostprocessor.slugify_skill("F#") == "f-sharp"
    assert ImplicitSkillPostprocessor.slugify_skill("C++") == "cpp"
    assert normalize_inflectional_slug("C++") == "cpp"
    assert normalize_canonical_skill(SkillPostprocessor.slugify_skill("C++")) == "c++"
    assert normalize_canonical_skill(SkillPostprocessor.slugify_skill("C#")) == "c#"
    assert normalize_canonical_skill("APIs") == "api"
    assert normalize_canonical_skill("thiết kế UI/UX") == "ui-ux"

    # Protected atomic slash term embedded inside Vietnamese phrase must NOT split
    assert (
        SkillPostprocessor.split_slash_skill_mention(
            "thiết kế UI/UX", "skill", "Engineering Practice", "Có kỹ năng thiết kế UI/UX cơ bản."
        )
        is None
    )
    # Independent slash compounds must still split
    assert SkillPostprocessor.split_slash_skill_mention(
        "ESLint/Prettier", "skill", "Technology/Tool", "Use ESLint/Prettier."
    ) == ["ESLint", "Prettier"]


def test_jsi_hyphenated_nice_to_have_and_creative_bigtech_sections():
    from matching_cv.research.skill_importance.requirement_semantics_parser import RequirementSemanticsParser
    from matching_cv.research.skill_importance.section_parser import JDSectionParser

    parser = RequirementSemanticsParser()
    rec_nth = parser.parse_requirement(
        "GCP",
        "- Có kinh nghiệm với GCP là một lợi thế (Nice-to-have).",
        section_type="requirements",
    )
    rec_must = parser.parse_requirement(
        "Kubernetes",
        "- Tối thiểu 4 năm kinh nghiệm vận hành Kubernetes ở môi trường production (Must-have).",
        section_type="requirements",
    )
    assert rec_nth.modality == "PREFERRED"
    assert rec_nth.modality_weight == pytest.approx(0.50)
    assert rec_must.modality == "MUST_HAVE"
    assert rec_must.modality_weight == pytest.approx(1.00)

    jd = (
        "About The Role\nBuild ML software.\n"
        "How You Will Make 10X Impact\nDesign ML applications.\n"
        "What You Should Have\nStrong Python and C++ skills.\n"
        "I'd Be Great If You Also Have These\nKnowledge of ML models.\n"
    )
    spans = JDSectionParser().parse_sections(jd)
    sec_types = [s.section_type for s in spans]
    assert "about" in sec_types
    assert "responsibilities" in sec_types
    assert "requirements" in sec_types
    assert "nice_to_have" in sec_types


def test_span_first_locator_splits_scraped_missing_space_sentences_without_breaking_tech_names():
    scraped_jd = (
        "What You Should Have\n"
        "Bachelor's degree in Computer Science, or equivalent practical experience."
        "4+ years of software development experience."
        "Strong programming skills (preferred Golang, C++ or Python)."
        "Solid data analysis and troubleshooting skills with Node.js and ASP.NET."
        "Experience in developing large scale cloud applications using APIs."
    )
    loc = SpanFirstLocator(doc_type="JD")
    go_spans = loc.locate_mention(scraped_jd, "Golang")
    assert len(go_spans) == 1
    assert go_spans[0].sentence == "Strong programming skills (preferred Golang, C++ or Python)."

    node_spans = loc.locate_mention(scraped_jd, "Node.js")
    assert len(node_spans) == 1
    assert "Node.js" in node_spans[0].sentence
    assert "ASP.NET" in node_spans[0].sentence
    assert "Golang" not in node_spans[0].sentence
    assert "cloud applications" not in node_spans[0].sentence


def test_eligibility_education_comma_or_list_degree_hierarchy_and_past_graduation():
    from matching_cv.app.eligibility.models import Education, Study
    from matching_cv.app.eligibility.rules import education

    cond_bs = Education(
        type="education",
        priority="required",
        quote="Bachelor's degree in Computer Science, a related technical field, or equivalent practical experience.",
        degree="Bachelor's degree in Computer Science, a related technical field, or equivalent practical experience",
        status="graduated",
    )
    cond_ms = Education(
        type="education",
        priority="required",
        quote="Master's degree in Computer Science",
        degree="Master's degree in Computer Science",
        status="graduated",
    )
    be_cs = Study(
        condition_id="C1",
        type="education",
        quote="Bachelor of Engineering:Computer Science, Bangalore,Expected in2013toBMSCE-",
        degree="Bachelor of Engineering:Computer Science",
        status=None,
    )
    ms_cs = Study(
        condition_id="C1",
        type="education",
        quote="Master of Science:Computer Science, Twin Cities, 2017",
        degree="Master of Science:Computer Science",
        status="graduated",
    )
    # Past year (2013) + comma-OR list + prefix stripping -> met
    assert education(cond_bs, [be_cs])[0] == "met"
    # Higher degree (Master) satisfies lower degree requirement (Bachelor)
    assert education(cond_bs, [ms_cs])[0] == "met"
    # Lower degree (Bachelor) must NOT satisfy Master requirement
    assert education(cond_ms, [be_cs])[0] == "insufficient_evidence"
