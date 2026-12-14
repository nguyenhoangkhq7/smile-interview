"""Transient provider failures must be observable, bounded, and preserve completed preparation work."""
import json
import logging
from threading import Barrier, Lock

import dspy
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.errors import ProviderUnavailableError, RATE_LIMIT_MESSAGE
from adaptive_questioning.evidence.models import BlueprintReview
from adaptive_questioning.evidence.planning import BlueprintBuilder
from adaptive_questioning.evidence.preparation_cache import CACHE_TTL_SECONDS, PreparationCache
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, skill


class ProviderError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__("upstream response with private account information")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_structured_retries_rate_limit_and_recovers(monkeypatch, caplog):
    waits = []
    monkeypatch.setattr("adaptive_questioning.evidence.provider.sleep", waits.append)
    provider = DSPyAssessmentProvider(lm=dspy.utils.DummyLM([]), compiled_dir=None)
    attempts = []

    def flaky_module(**_kwargs):
        attempts.append(True)
        if len(attempts) == 1:
            raise ProviderError(429)
        return "recovered"

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert provider._structured("blueprint", flaky_module, "{}", retries=1) == "recovered"
    assert len(attempts) == 2
    assert len(waits) == 1
    assert "private account information" not in caplog.text


def test_structured_does_not_retry_401_and_does_not_swallow_value_errors(monkeypatch):
    waits = []
    monkeypatch.setattr("adaptive_questioning.evidence.provider.sleep", waits.append)
    provider = DSPyAssessmentProvider(lm=dspy.utils.DummyLM([]), compiled_dir=None)

    with pytest.raises(ProviderUnavailableError) as err:
        provider._structured("blueprint", lambda **_: (_ for _ in ()).throw(ProviderError(401)), "{}")
    assert err.value.status == 401
    assert waits == []
    with pytest.raises(ValueError, match="invalid rubric"):
        provider._structured("blueprint", lambda **_: (_ for _ in ()).throw(ValueError("invalid rubric")), "{}")


def test_completed_batches_are_reused_after_one_batch_fails(caplog):
    class PartialFailureProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.calls = {}
            self.lock, self.barrier = Lock(), Barrier(3)
            self.fail = True

        def blueprint(self, context):
            keys = tuple(entry["requirement_id"] for entry in json.loads(context)["entries"])
            with self.lock:
                self.calls[keys] = self.calls.get(keys, 0) + 1
                first_wave = sum(self.calls.values()) <= 3
            if first_wave:
                self.barrier.wait(timeout=5)
            if "skill-6:inferred" in keys and self.fail:
                raise RuntimeError("transient worker error")
            return super().blueprint(context)

    provider, cache = PartialFailureProvider(), PreparationCache()
    skills = [skill(f"skill-{index}") for index in range(9)]
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with pytest.raises(RuntimeError):
            BlueprintBuilder(provider, cache=cache).build(skills)
        provider.fail = False
        result = BlueprintBuilder(provider, cache=cache).build(skills)
    assert len(result.objectives) == 9
    assert sorted(provider.calls.values()) == [1, 1, 2]
    assert "interview.blueprint.cache_hit" in caplog.text


def test_cache_returns_independent_results_and_expires():
    clock, calls = Clock(), []
    cache = PreparationCache(clock=clock)
    provider = ScriptedProvider()
    key = "postgresql:inferred"

    def compute():
        calls.append(True)
        return BlueprintBuilder(provider).build([skill()])

    first = cache.get_or_compute(key, compute)
    claim = first.objectives[0].claim
    first.objectives[0].claim = "changed by validation"
    assert cache.get_or_compute(key, compute).objectives[0].claim == claim
    assert len(calls) == 1
    clock.now += CACHE_TTL_SECONDS + 1
    cache.get_or_compute(key, compute)
    assert len(calls) == 2


def test_rejected_single_requirement_retried_without_regenerating_approved_siblings():
    class ReviewingProvider(ScriptedProvider):
        def __init__(self):
            super().__init__()
            self.batches = []

        def blueprint(self, context):
            keys = tuple(entry["requirement_id"] for entry in json.loads(context)["entries"])
            self.batches.append(keys)
            return super().blueprint(context)

        def review_blueprint(self, context, keys):
            if len(self.batches) == 1 and "slow:inferred" in keys:
                return BlueprintReview(rubric_corrections={"slow:inferred": "Narrow the scope"})
            return BlueprintReview()

    provider = ReviewingProvider()
    builder = BlueprintBuilder(provider, cache=PreparationCache())
    skills = [skill("ready"), skill("slow")]
    result = builder.build(skills)
    assert len(result.objectives) == 2
    assert provider.batches == [("ready:inferred", "slow:inferred"), ("slow:inferred",)]


def test_blueprint_outage_falls_back_to_deterministic_scaffold_with_zero_failure():
    class OutageProvider(ScriptedProvider):
        def blueprint(self, context):
            raise ProviderUnavailableError(RATE_LIMIT_MESSAGE, status=429)

    result = BlueprintBuilder(OutageProvider()).build([skill("postgresql")])
    assert len(result.objectives) == 1
    assert result.objectives[0].skill_id == "postgresql"
    assert result.objectives[0].criteria[0].variants[0].evidence_role == "TARGET"


def test_exhausted_rate_limit_on_intent_returns_visible_503_with_correlated_logs(caplog):
    class UnavailableProvider(ScriptedProvider):
        def candidate_intent(self, context):
            raise ProviderUnavailableError(RATE_LIMIT_MESSAGE, status=429)

    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(UnavailableProvider())
    with caplog.at_level(logging.INFO, logger="uvicorn.error"), TestClient(app) as client:
        response = client.post("/api/v2/interview/candidate-intent", json={
            "session_id": "recovery-503",
            "question": "Hãy mô tả chỉ mục PostgreSQL.",
            "candidate_response": "Em dùng B-tree.",
        })
    assert response.status_code == 503
    assert response.json() == {"detail": RATE_LIMIT_MESSAGE}
    assert "session_id=recovery-503" in caplog.text
    assert "interview.request.failed" in caplog.text
    assert "private account information" not in response.text + caplog.text
