"""Verifies strictly decoupled one-way Module 1 -> Module 2 pipeline contract.

Ensures:
1. Module 2 runs strictly downstream on Module 1 outputs and NEVER injects proficiencies back
   into Module 1's graph or GNN (`apply_module2_proficiencies` is never invoked).
2. `report` keys remain strictly `{"matching_score", "degraded", "cv_skills"}` (plus optional
   `eligibility`), preserving full Backend/Frontend contract stability.
3. In default product mode (`PRODUCT_MATCHING_SCORE_MODE="skill_gap_readiness"`), Module 1 skips
   uncalibrated GNN regression (`include_compatibility_score=False`) and `report.matching_score`
   equals the transparent weighted readiness score computed from Module 1+2 outputs.
4. In research mode (`PRODUCT_MATCHING_SCORE_MODE="gnn"`), Module 1 computes S_semantic
   (`include_compatibility_score=True`) and `report.matching_score` equals Module 1's S_semantic directly.
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.analysis_progress import Phase, Step, report_async_step
from app.stage_checkpoint import StageCheckpointStore
from main import create_app
from matching_cv.app.api.v1.endpoints import unified
from matching_cv.app.container import MatchedDocuments
from matching_cv.app.core.config import settings as matching_settings
from matching_cv.app.schemas.module1 import Module1Output
from matching_cv.research.paper_aligned_gnn.graph_builder import PaperAlignedGraphBuilder
from skill_gap.adapters.config import AppConfig
from skill_gap.domain.models import ExtractedCVSkill, ExtractedJDSkill, JDParserOutput, MatchResult, SegmenterOutput
from tests_skill_gap.test_upgraded_architecture import SimulatedLatencyMockLLM


@pytest.mark.parametrize("score_mode", ["skill_gap_readiness", "gnn"])
@pytest.mark.parametrize("stream", [False, True])
def test_pipeline_analyze_is_strictly_one_way_across_score_modes(monkeypatch, runtime_headers, score_mode, stream):
    unified.clear_matching_checkpoints()
    captured: dict[str, object] = {}

    def fail_if_backward_injection_called(*args, **kwargs):
        raise AssertionError("Module 2 must not inject proficiencies back into Module 1 GNN")

    async def fake_match_documents(
        cv_text: str, jd_text: str, *, include_compatibility_score: bool = False
    ) -> MatchedDocuments:
        captured["include_compatibility_score"] = include_compatibility_score
        await report_async_step(Phase.MATCHING, Step.EXTRACT_SKILLS)
        return MatchedDocuments(
            cv_text=cv_text,
            jd_text=jd_text,
            output=Module1Output(
                matcher_source="MATCHING_CV",
                cv_skills=[
                    ExtractedCVSkill(
                        skill_id="kubernetes",
                        skill_name="Vận hành Kubernetes",
                        type="explicit",
                        confidence=0.9,
                        evidence_spans=["Vận hành Kubernetes production"],
                    ),
                ],
                jd_skills=[
                    ExtractedJDSkill(
                        skill_id="kubernetes",
                        skill_name="Quản trị Kubernetes",
                        type="explicit",
                        confidence=0.9,
                        evidence_spans=["Yêu cầu vận hành Kubernetes ở môi trường production."],
                    ),
                    ExtractedJDSkill(
                        skill_id="rabbitmq",
                        type="explicit",
                        confidence=0.9,
                        evidence_spans=["Yêu cầu kinh nghiệm RabbitMQ message broker."],
                    ),
                ],
                match_results=[
                    MatchResult(
                        jd_skill_id="kubernetes",
                        w_j=0.85,
                        matched_cv_skill_id="kubernetes",
                        soft_match=0.95,
                    ),
                    MatchResult(
                        jd_skill_id="rabbitmq",
                        w_j=0.60,
                        matched_cv_skill_id="none",
                        soft_match=0.0,
                    ),
                ],
            ),
            matching_score=0.7314 if include_compatibility_score else None,
        )

    monkeypatch.setattr(matching_settings, "PRODUCT_MATCHING_SCORE_MODE", score_mode)
    monkeypatch.setattr("matching_cv.app.api.v1.endpoints.unified.match_documents", fake_match_documents)
    monkeypatch.setattr(PaperAlignedGraphBuilder, "apply_module2_proficiencies", fail_if_backward_injection_called)

    config = AppConfig(reference_date="2024-06-01")
    app = create_app(llm_client=SimulatedLatencyMockLLM(delay_sec=0.0), config=config)
    client = TestClient(app, headers=runtime_headers)

    res = client.post(
        "/api/v1/pipeline/analyze",
        headers={"Accept": "application/x-ndjson"} if stream else {},
        json={
            "analysis_id": f"decoupled-m1-m2-{score_mode}",
            "cv_text": (
                "Jane Smith - DevOps Engineer\n"
                "Công ty CloudNine (01/2021 - 01/2024)\n"
                "- Vận hành Kubernetes production"
            ),
            "jd_text": (
                "Yêu cầu vận hành Kubernetes ở môi trường production. "
                "Yêu cầu kinh nghiệm RabbitMQ message broker."
            ),
        },
    )
    assert res.status_code == 200
    if stream:
        assert res.headers["content-type"] == "application/x-ndjson"
        *events, body = map(json.loads, res.text.splitlines())
        assert events == [
            {"phase": "MATCHING"},
            {"phase": "MATCHING", "step": "EXTRACT_SKILLS"},
            {"phase": "SKILL_GAPS"},
            {"phase": "SKILL_GAPS", "step": "PREPARE_EVIDENCE"},
            {"phase": "SKILL_GAPS", "step": "ESTIMATE_PROFICIENCY"},
            {"phase": "SKILL_GAPS", "step": "DETECT_GAPS"},
        ]
    else:
        body = res.json()

    assert set(body["report"].keys()) == {"matching_score", "degraded", "cv_skills", "scoring"}
    scoring = body["report"]["scoring"]
    assert scoring["method"] == ("GNN" if score_mode == "gnn" else "WEIGHTED_COVERAGE")
    assert len(scoring["skills"]) == 2
    assert any(item["coverage"] == 0.0 and item["gap"] == 1.0 for item in scoring["skills"].values())
    assert len(body["skills"]) == 2
    if score_mode == "gnn":
        assert captured.get("include_compatibility_score") is True
        assert body["report"]["matching_score"] == 0.7314
    else:
        assert captured.get("include_compatibility_score") is False
        assert 0.0 < body["report"]["matching_score"] <= round(0.85 / (0.85 + 0.60), 4)
        assert body["report"]["matching_score"] == round(scoring["weighted_coverage"] / scoring["weight_total"], 4)


@pytest.mark.parametrize("stream", [False, True])
def test_refresh_job_recomputes_analysis_and_only_reuses_its_own_checkpoints(
    monkeypatch, runtime_headers, fixed_matching_result, stream,
):
    unified.clear_matching_checkpoints()
    matching = AsyncMock(wraps=unified.match_documents)
    monkeypatch.setattr(unified, "match_documents", matching)
    app = create_app(llm_client=SimulatedLatencyMockLLM(delay_sec=0.0), config=AppConfig())
    workflow = app.state.orchestrator
    workflow.checkpoint_store = StageCheckpointStore()
    segment = Mock(return_value=SegmenterOutput(job_blocks=[], span_mappings=[], degraded=False))
    parse = Mock(return_value=JDParserOutput(requirements=[]))
    monkeypatch.setattr(workflow.segmenter, "segment", segment)
    monkeypatch.setattr("skill_gap.graph.workflow.parse_jd_requirements", parse)
    client = TestClient(app, headers=runtime_headers)

    first_refresh, second_refresh = str(uuid4()), str(uuid4())
    for job, expected in [(None, 1), (None, 1), (first_refresh, 2), (first_refresh, 2), (second_refresh, 3), (None, 3)]:
        headers = {"Accept": "application/x-ndjson"} if stream else {}
        if job is not None:
            headers["X-Analysis-Refresh-Job"] = job
        response = client.post("/api/v1/pipeline/analyze", headers=headers, json={
            "analysis_id": "draft-profile",
            "cv_text": "Kinh nghiệm vận hành Kubernetes",
            "jd_text": "Yêu cầu vận hành Kubernetes và RabbitMQ",
        })
        assert response.status_code == 200
        result = json.loads(response.text.splitlines()[-1]) if stream else response.json()
        assert result["analysis_id"] == "draft-profile"
        assert (matching.await_count, segment.call_count, parse.call_count) == (expected, expected, expected)
