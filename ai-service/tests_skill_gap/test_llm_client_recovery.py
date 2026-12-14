from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app.provider_routing import ProviderUnavailable
from skill_gap.adapters.llm_client import DSPyLLMClient
from skill_gap.services.resume_segmenter import JobBlockExtraction
from skill_gap.services.task_evidence import TaskComparisons, compare_task_evidence
from skill_gap.domain.enums import SemanticAlignment
from skill_gap.domain.models import JobTask, SkillGapResult


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("AI_RETRY_JITTER_RATIO", "0")
    monkeypatch.delenv("SKILL_GAP_FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_FALLBACK_MODEL", raising=False)
    llm = DSPyLLMClient(api_key="test-key", model="test/model")
    pause = Mock()
    monkeypatch.setattr("skill_gap.adapters.llm_client.sleep", pause)
    return llm, pause


def test_module2_job_extraction_recovers_within_the_same_call(client, monkeypatch):
    llm, pause = client
    extract = Mock(side_effect=[
        ProviderUnavailable(500), ProviderUnavailable(503), SimpleNamespace(job_blocks=[]),
    ])
    monkeypatch.setattr(llm, "job_extractor_module", extract)

    result = llm.complete("CV Text:\nBackend engineer", JobBlockExtraction)

    assert result.job_blocks == []
    assert extract.call_args_list == [call(cv_text="Backend engineer")] * 3
    assert pause.call_args_list == [call(1.0), call(2.5)]


@pytest.mark.parametrize(("status", "attempts"), [(500, 3), (401, 1), (402, 1)])
def test_module2_provider_retries_are_bounded(client, monkeypatch, status, attempts):
    llm, pause = client
    extract = Mock(side_effect=ProviderUnavailable(status))
    monkeypatch.setattr(llm, "job_extractor_module", extract)

    with pytest.raises(ProviderUnavailable) as error:
        llm.complete("CV Text:\nBackend engineer", JobBlockExtraction)

    assert error.value.status == status
    assert extract.call_count == attempts
    assert pause.call_count == attempts - 1


def test_task_comparisons_uses_dspy_module_and_propagates_provider_unavailable(client, monkeypatch):
    llm, pause = client
    compare = Mock(side_effect=ProviderUnavailable(503))
    monkeypatch.setattr(llm, "task_evidence_module", compare)

    task = JobTask(task_id="t1", evidence_spans=["Build REST API"], required_level=3.0, source_outcomes=["Build REST API"])
    row = SkillGapResult(
        jd_skill_id="python",
        semantic_alignment=SemanticAlignment.MISSING,
        matched_cv_skill_id=None,
        is_substituted=False,
        gap_magnitude=1.0,
        priority=0.5,
        required_proficiency=3.0,
        candidate_proficiency=1.0,
        importance_weight=0.5,
        job_tasks=[task],
    )

    with pytest.raises(ProviderUnavailable) as error:
        compare_task_evidence(llm, "Built Python APIs", [row])

    assert error.value.status == 503
    assert compare.call_count == 3
    assert pause.call_count == 2
