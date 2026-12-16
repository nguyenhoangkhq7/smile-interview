"""Tests for AI reliability hardening: error codes, runtime caching, slot isolation, fallbacks, checkpoints."""
import asyncio
import base64
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import dspy
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from adaptive_questioning.evidence.errors import (
    JudgmentUnavailableError,
    ProviderUnavailableError,
    QuestionUnavailableError,
)
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider, _build_openrouter_lm
from adaptive_questioning.evidence.routes import execute
from app import ai_runtime, provider_routing as routing
from app.openrouter_transport import openrouter_http_client
from app.stage_checkpoint import StageCheckpointStore
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.domain.models import ExtractedCVSkill, ExtractedJDSkill, JDParserOutput, SegmenterOutput
from skill_gap.graph.workflow import SkillGapWorkflow
from skill_gap.services.resume_segmenter import JobBlockExtraction


@pytest.fixture(autouse=True)
def reset_state():
    ai_runtime.clear_runtime_cache()
    routing._slots.cache_clear()
    routing._circuit.cache_clear()
    yield
    ai_runtime.clear_runtime_cache()
    routing._slots.cache_clear()
    routing._circuit.cache_clear()


def _seal_runtime(key: bytes, revision: int) -> str:
    nonce = b"\x01" * 12
    body = json.dumps({"revision": revision, "settings": None, "credentials": {}}).encode()
    encrypted = nonce + AESGCM(key).encrypt(nonce, body, ai_runtime.PAYLOAD_CONTEXT)
    return base64.urlsafe_b64encode(encrypted).decode().rstrip("=")


def test_ai_runtime_caches_and_serves_stale_on_backend_failure(tmp_path, monkeypatch):
    key = os.urandom(32)
    key_file = tmp_path / "ai-runtime.key"
    key_file.write_bytes(key)
    monkeypatch.setenv("AI_RUNTIME_KEY_FILE", str(key_file))
    monkeypatch.setenv("AI_RUNTIME_BACKEND_URL", "http://backend.local")
    monkeypatch.setenv("AI_RUNTIME_CACHE_TTL_SECONDS", "60")
    monkeypatch.setenv("AI_RUNTIME_STALE_TTL_SECONDS", "300")
    monkeypatch.setattr(ai_runtime, "_FETCH_RETRY_DELAY_SECONDS", 0.0)

    calls = {"count": 0, "fail": False, "revision": 1}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["fail"]:
            return httpx.Response(503)
        return httpx.Response(200, json={"payload": _seal_runtime(key, calls["revision"])})

    app = FastAPI()
    app.middleware("http")(ai_runtime.runtime_middleware)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/v2/test")
    async def endpoint():
        return {"revision": ai_runtime.active.get().revision}

    headers = {ai_runtime.TOKEN_HEADER: ai_runtime.machine_token(key)}
    app.state.ai_runtime_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/api/v2/test").status_code == 401
            assert client.get("/api/v2/test", headers={ai_runtime.TOKEN_HEADER: "wrong"}).status_code == 401

            assert client.get("/api/v2/test", headers=headers).json() == {"revision": 1}
            assert client.get("/api/v2/test", headers=headers).json() == {"revision": 1}
            assert calls["count"] == 1  # Second request served from TTL cache

            # Force cache expiry and fail backend -> stale cache keeps request alive
            monkeypatch.setenv("AI_RUNTIME_CACHE_TTL_SECONDS", "0")
            calls["fail"] = True
            resp = client.get("/api/v2/test", headers=headers)
            assert resp.status_code == 200
            assert resp.json() == {"revision": 1}
            assert calls["count"] == 3  # 1 initial + 2 retry attempts before stale fallback

            # Without cached runtime, backend failure returns 503 with explicit error_code
            ai_runtime.clear_runtime_cache()
            fail_resp = client.get("/api/v2/test", headers=headers)
            assert fail_resp.status_code == 503
            assert fail_resp.json()["error_code"] == ai_runtime.RUNTIME_CONFIG_ERROR_CODE
            assert fail_resp.headers[ai_runtime.ERROR_CODE_HEADER] == ai_runtime.RUNTIME_CONFIG_ERROR_CODE
    finally:
        asyncio.run(app.state.ai_runtime_http.aclose())


def test_background_key_prefers_admin_runtime_openrouter_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_BACKGROUND_API_KEY", "env-bg-key")
    assert routing.background_key("env-main-key") == "env-bg-key"

    monkeypatch.delenv("OPENROUTER_BACKGROUND_API_KEY", raising=False)
    assert routing.background_key("env-main-key") == "env-main-key"

    monkeypatch.setenv("OPENROUTER_BACKGROUND_API_KEY", "env-bg-key")
    token = ai_runtime.active.set(ai_runtime.Runtime(revision=2, credentials={"openRouterKey": "admin-runtime-key"}))
    try:
        assert routing.background_key("env-main-key") == "admin-runtime-key"
    finally:
        ai_runtime.active.reset(token)


def test_code_runner_probe_disabled_and_http_up(monkeypatch):
    pytest.importorskip("torch")
    from app import ai_runtime_probes

    monkeypatch.delenv("CODE_RUNNER_SOCKET", raising=False)
    monkeypatch.delenv("CODE_RUNNER_URL", raising=False)
    monkeypatch.delenv("CODE_RUNNER_API_KEY", raising=False)
    disabled = asyncio.run(ai_runtime_probes._code_runner_probe())
    assert disabled["id"] == "code_runner"
    assert disabled["status"] == "DISABLED"

    monkeypatch.setenv("CODE_RUNNER_URL", "http://code-runner.internal:8090")
    monkeypatch.setenv("CODE_RUNNER_API_KEY", "runner-secret")
    seen_auth = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization"))
        assert str(request.url) == "http://code-runner.internal:8090/health"
        return httpx.Response(200, json={"status": "ok", "languages": ["python", "javascript"]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_runtime_probes.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), timeout=kwargs.get("timeout")),
    )
    up = asyncio.run(ai_runtime_probes._code_runner_probe())
    assert up["id"] == "code_runner"
    assert up["status"] == "UP"
    assert "python, javascript" in up["detail"]
    assert seen_auth == ["Bearer runner-secret"]


def test_prewarm_scope_yields_immediately_without_blocking_live_requests(monkeypatch):
    monkeypatch.setenv("EVIDENCE_LIVE_CONCURRENCY", "1")
    with routing.provider_slot(routing.INTERVIEW, wait=0.1):
        with routing.prewarm_scope():
            with pytest.raises(routing.ProviderUnavailable) as exc:
                with routing.provider_slot(routing.INTERVIEW, wait=10.0):
                    pytest.fail("prewarm must not wait for occupied live slots")
            assert exc.value.code == routing.ERROR_CODE_SLOT_EXHAUSTED


def test_background_slot_wait_defaults_to_30s():
    assert routing.slot_wait_seconds(routing.BACKGROUND) == 30.0
    assert routing.slot_wait_seconds(routing.INTERVIEW) == 10.0


def test_openrouter_http_client_uses_60s_read_timeout_and_module3_uses_ipv4_client(monkeypatch):
    client = openrouter_http_client()
    try:
        assert client.timeout.read == 60.0
        assert client.timeout.connect == 10.0
    finally:
        client.close()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    lm = _build_openrouter_lm("qwen/qwen3.7-flash")
    assert lm.kwargs.get("client") is not None


def test_module3_fails_over_to_openrouter_secondary_model_on_503(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "qwen/qwen3.7-flash")
    monkeypatch.setenv("OPENROUTER_FAST_MODEL", "qwen/qwen3.7-flash")
    monkeypatch.delenv("AI_INTERVIEW_OPENROUTER_FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("AI_INTERVIEW_FALLBACK_API_KEY", raising=False)
    monkeypatch.delenv("AI_INTERVIEW_FALLBACK_MODEL", raising=False)
    monkeypatch.setenv("OPENROUTER_FALLBACK_MODEL", "google/gemini-3.1-flash-lite")

    provider = DSPyAssessmentProvider()
    seen_models = []
    seen_extra = []

    def opening(**kwargs):
        lm = dspy.settings.lm
        seen_models.append(lm.model)
        seen_extra.append(lm.kwargs.get("extra_body"))
        if lm.model == "openrouter/qwen/qwen3.7-flash":
            raise routing.ProviderUnavailable(503)
        return dspy.Prediction(greeting={"text": "Xin chào bạn đến với buổi phỏng vấn mô phỏng."})

    provider.opening_module = opening
    result = provider.opening_greeting("{}")
    assert "Xin chào" in result.text
    assert seen_models == [
        "openrouter/qwen/qwen3.7-flash",
        "openrouter/google/gemini-3.1-flash-lite",
    ]
    assert seen_extra[0]["provider"] == {"allow_fallbacks": True, "require_parameters": True}
    # Ensure original configured LM kwargs remain clean
    assert provider.question_lm.kwargs["extra_body"] == {"reasoning": {"effort": "none"}}


def test_module2_switches_to_fallback_model_and_applies_jitter(monkeypatch):
    monkeypatch.setenv("SKILL_GAP_FALLBACK_MODEL", "google/gemini-3.1-flash-lite")
    monkeypatch.setenv("AI_RETRY_JITTER_RATIO", "0.25")
    llm = DSPyLLMClient(api_key="test-key", model="qwen/qwen3.7-flash")
    pauses = []
    monkeypatch.setattr("skill_gap.adapters.llm_client.sleep", pauses.append)
    seen_models = []

    def extract(cv_text):
        seen_models.append(dspy.settings.lm.model)
        if len(seen_models) == 1:
            raise routing.ProviderUnavailable(503)
        return SimpleNamespace(job_blocks=[])

    monkeypatch.setattr(llm, "job_extractor_module", extract)
    result = llm.complete("CV Text:\nBackend engineer", JobBlockExtraction)
    assert result.job_blocks == []
    assert seen_models == [
        "openrouter/qwen/qwen3.7-flash",
        "openrouter/google/gemini-3.1-flash-lite",
    ]
    assert len(pauses) == 1
    assert 1.0 <= pauses[0] <= 1.25


def test_skill_gap_stage_checkpoint_reuses_completed_branch_on_retry(monkeypatch):
    checkpoints = StageCheckpointStore(ttl_seconds=60)
    segmenter = Mock()
    segmenter.segment.return_value = SegmenterOutput(job_blocks=[], span_mappings=[], degraded=False)
    jd_parse = Mock(side_effect=[
        routing.ProviderUnavailable(503),
        JDParserOutput(requirements=[], degraded=False),
    ])
    monkeypatch.setattr("skill_gap.graph.workflow.parse_jd_requirements", jd_parse)
    estimator = Mock()
    gap_detector = Mock()
    gap_detector.detect.return_value = []

    workflow = SkillGapWorkflow(
        llm_client=Mock(),
        segmenter=segmenter,
        estimator=estimator,
        gap_detector=gap_detector,
        checkpoint_store=checkpoints,
    )
    cv_skills = [
        ExtractedCVSkill(
            skill_id="py", skill_name="Python", type="explicit", confidence=0.95,
            evidence_spans=["Built APIs in Python"],
        )
    ]
    jd_skills = [
        ExtractedJDSkill(
            skill_id="py", skill_name="Python", type="explicit", confidence=0.95,
            evidence_spans=["Need Python"],
        )
    ]

    with pytest.raises(routing.ProviderUnavailable):
        workflow.run_pipeline_with_report("cv text", "jd text", cv_skills, jd_skills, [])

    results, report = workflow.run_pipeline_with_report("cv text", "jd text", cv_skills, jd_skills, [])
    assert results == []
    assert report.degraded is False
    # segment_cv succeeded on first run and was reused from checkpoint on retry!
    assert segmenter.segment.call_count == 1
    assert jd_parse.call_count == 2


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (QuestionUnavailableError("bad q"), "AI_QUESTION_VALIDATION_EXHAUSTED"),
        (JudgmentUnavailableError("bad j"), "AI_JUDGMENT_VALIDATION_EXHAUSTED"),
        (ProviderUnavailableError("rate", status=429), "AI_RATE_LIMITED"),
        (routing.ProviderUnavailable(503, code=routing.ERROR_CODE_SLOT_EXHAUSTED), "AI_SLOT_EXHAUSTED"),
    ],
)
def test_routes_execute_sets_specific_error_code_header(error, expected_code):
    def failing_op(_payload):
        raise error

    with pytest.raises(Exception) as exc_info:
        execute(failing_op, SimpleNamespace(session_id="s1"))
    assert exc_info.value.status_code == 503
    assert exc_info.value.headers[ai_runtime.ERROR_CODE_HEADER] == expected_code


def test_stage_checkpoint_store_ttl_lru_and_revision_isolation():
    now = [100.0]
    store = StageCheckpointStore(ttl_seconds=60.0, max_entries=2, clock=lambda: now[0])
    store.put("matching_cv", {"skills": ["Python"]}, 1, False, "cv-a", "jd-a")

    hit = store.get("matching_cv", 1, False, "cv-a", "jd-a")
    assert hit == {"skills": ["Python"]}
    # Mutating returned copy must not pollute cached checkpoint
    hit["skills"].append("Rust")
    assert store.get("matching_cv", 1, False, "cv-a", "jd-a") == {"skills": ["Python"]}
    # Different runtime revision misses old checkpoint
    assert store.get("matching_cv", 2, False, "cv-a", "jd-a") is None

    # LRU eviction at max_entries=2
    store.put("matching_cv", {"skills": ["Go"]}, 1, False, "cv-b", "jd-b")
    store.put("matching_cv", {"skills": ["Java"]}, 1, False, "cv-c", "jd-c")
    assert store.get("matching_cv", 1, False, "cv-a", "jd-a") is None
    assert store.get("matching_cv", 1, False, "cv-c", "jd-c") == {"skills": ["Java"]}

    # TTL expiration
    now[0] += 61.0
    assert store.get("matching_cv", 1, False, "cv-c", "jd-c") is None
