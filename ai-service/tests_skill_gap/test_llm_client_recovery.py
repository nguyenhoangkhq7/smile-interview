from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app.provider_routing import ProviderUnavailable
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.services.resume_segmenter import JobBlockExtraction


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("AI_RETRY_JITTER_RATIO", "0")
    monkeypatch.delenv("SKILL_GAP_FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_FALLBACK_MODEL", raising=False)
    fallback = Mock()
    llm = DSPyLLMClient(api_key="test-key", model="test/model", fallback_client=fallback)
    pause = Mock()
    monkeypatch.setattr("skill_gap.adapters.llm_client.sleep", pause)
    return llm, pause, fallback


def test_module2_job_extraction_recovers_within_the_same_call(client, monkeypatch):
    llm, pause, fallback = client
    extract = Mock(side_effect=[
        ProviderUnavailable(500), ProviderUnavailable(503), SimpleNamespace(job_blocks=[]),
    ])
    monkeypatch.setattr(llm, "job_extractor_module", extract)

    result = llm.complete("CV Text:\nBackend engineer", JobBlockExtraction)

    assert result.job_blocks == []
    assert extract.call_args_list == [call(cv_text="Backend engineer")] * 3
    assert pause.call_args_list == [call(1.0), call(2.5)]
    fallback.complete.assert_not_called()


@pytest.mark.parametrize(("status", "attempts"), [(500, 3), (401, 1), (402, 1)])
def test_module2_provider_retries_are_bounded(client, monkeypatch, status, attempts):
    llm, pause, fallback = client
    extract = Mock(side_effect=ProviderUnavailable(status))
    monkeypatch.setattr(llm, "job_extractor_module", extract)

    with pytest.raises(ProviderUnavailable) as error:
        llm.complete("CV Text:\nBackend engineer", JobBlockExtraction)

    assert error.value.status == status
    assert extract.call_count == attempts
    assert pause.call_count == attempts - 1
    fallback.complete.assert_not_called()
