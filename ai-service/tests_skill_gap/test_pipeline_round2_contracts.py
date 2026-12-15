"""Contracts preserved while consolidating product orchestration and legacy adapters."""
import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import UploadFile
import pytest

from skill_gap.adapters.task_client import LegacyTaskClient, task_client


@pytest.mark.parametrize("with_score", [False, True])
def test_product_facade_preserves_existing_pipeline_arguments(with_score):
    from matching_cv.app.services.product_pipeline import run_product_pipeline

    result = object()
    pipeline = SimpleNamespace(execute_pipeline=AsyncMock(return_value=result))
    assert asyncio.run(run_product_pipeline(pipeline, "CV", "JD", include_compatibility_score=with_score)) is result
    pipeline.execute_pipeline.assert_awaited_once_with(
        cv_file=None, jd_file=None, cv_text="CV", jd_text="JD", enable_skill_importance=True,
        include_compatibility_score=with_score, encode_evidences_and_requirements=False,
        build_public_context_only=True,
    )


@pytest.mark.parametrize(("method", "args", "schema_name", "expected"), [
    ("extract_job_blocks", ("CV nguyên văn\n",), "JobBlockExtraction",
     "Extract all work experience JobBlocks from the CV.\n\nCV Text:\nCV nguyên văn\n"),
    ("map_spans", ("[j1] Java", "- API"), "SpanMappingExtraction",
     'Job Blocks:\n[j1] Java\n\nEvidence Spans to map:\n- API\n\nAssign "UNASSIGNED" when a span is outside all job blocks.'),
    ("analyze_span_richness", ("Java, SQL", '{"span_1":"API"}'), "SpanAnalysisList",
     'Analyze CV evidence for skill "Java, SQL". Label concrete project work RICH_CONTEXT, '
     'bare keywords or generic claims LIST_ONLY, and unclear or peripheral work AMBIGUOUS. '
     'Return one analysis per input ID and set the span field to that ID.\n\nSpans:\n{"span_1":"API"}'),
    ("compare_task_evidence", ('{"tasks":[]}',), "TaskComparisons",
     'Compare each JD duty against the numbered CV passages and return TaskComparisons.\nData:\n{"tasks":[]}'),
])
def test_legacy_adapter_keeps_exact_prompt_schema_and_result(method, args, schema_name, expected):
    client = SimpleNamespace(complete=Mock(return_value=object()))
    result = getattr(LegacyTaskClient(client), method)(*args)
    assert result is client.complete.return_value
    actual_prompt, schema = client.complete.call_args.args
    assert actual_prompt == expected
    assert schema.__name__ == schema_name


def test_legacy_jd_audit_retains_existing_prompt_factory():
    from skill_gap.services.jd_source_coverage import JDSourceAudit, _audit_prompt

    client = SimpleNamespace(complete=Mock(return_value=object()))
    payload = '{"jd":"JD nguyên văn","blocks":[]}'
    assert LegacyTaskClient(client).audit_jd_sources(payload) is client.complete.return_value
    client.complete.assert_called_once_with(_audit_prompt(payload), JDSourceAudit)


def test_typed_selection_remains_class_based_and_is_not_cached():
    class Client:
        supports_typed_dspy = False

    client = Client()
    client.supports_typed_dspy = True  # An instance flag did not select typed DSPy before the refactor.
    assert isinstance(task_client(client), LegacyTaskClient)
    Client.supports_typed_dspy = True
    assert task_client(client) is client
    Client.supports_typed_dspy = False
    assert isinstance(task_client(client), LegacyTaskClient)


@pytest.mark.parametrize(("schema_name", "prompt", "method", "expected"), [
    ("JobBlockExtraction", "CV Text:\n CV Text: original \n", "extract_job_blocks", ("CV Text: original",)),
    ("SpanMappingExtraction", "Job Blocks:\n[j1] Java\nEvidence Spans to map:\n- API\nAssign stop", "map_spans", ("[j1] Java", "- API")),
    ("JDSourceAudit", 'Data:\n {"blocks":[]} \n', "audit_jd_sources", ('{"blocks":[]}',)),
    ("SpanAnalysisList", 'skill "java"\nSpans:\n {"span_1":"x"} \n', "analyze_span_richness", ("java", '{"span_1":"x"}')),
    ("TaskComparisons", 'Data:\n {"tasks":[]} \n', "compare_task_evidence", ('{"tasks":[]}',)),
])
def test_complete_entrypoint_keeps_legacy_parsing(schema_name, prompt, method, expected):
    from skill_gap.adapters.llm_client import DSPyLLMClient

    client = DSPyLLMClient.__new__(DSPyLLMClient)
    operation = Mock(return_value=object())
    setattr(client, method, operation)
    schema = type(schema_name, (), {})
    assert client.complete(prompt, schema) is operation.return_value
    operation.assert_called_once_with(*expected)


def test_requirements_reuse_exact_jd_parsing_without_cross_request_state(monkeypatch):
    from adaptive_questioning.evidence import planning
    from adaptive_questioning.evidence.models import InterviewSkill, VerificationSources
    from skill_gap.domain.models import JobTask

    jd = "Responsibilities:\n- Build REST APIs.\n- Write SQL queries.\nRequirements:\nJava.\nNice to have:\nDocker."
    parser = planning.source_blocks
    blocks = parser(jd)
    tasks = [JobTask(task_id=str(index), evidence_spans=[block.text], required_level=3,
                     source_start=block.start, source_outcomes=[block.text]) for index, block in enumerate(blocks[:2])]
    rows = [InterviewSkill(jd_skill_id="backend", required_proficiency=3, job_tasks=tasks),
            InterviewSkill(jd_skill_id="java", required_proficiency=2, jd_evidence_spans=["Java."]),
            InterviewSkill(jd_skill_id="docker", required_proficiency=2, jd_evidence_spans=["Docker."])]
    spy = Mock(wraps=parser)
    monkeypatch.setattr(planning, "source_blocks", spy)
    sources = VerificationSources(jd_document=jd)
    first = planning.requirements_for(rows, sources)
    assert spy.call_count == 3
    assert [call.args[0] for call in spy.call_args_list] == [jd, "Java.", "Docker."]
    assert first["java:inferred"]["requirement_kind"] == "REQUIRED"
    assert first["docker:inferred"]["requirement_kind"] == "OPTIONAL"
    assert planning.requirements_for(rows, sources) == first
    assert spy.call_count == 6
    for task in tasks:
        task.source_start += 1
    with pytest.raises(ValueError, match="verified JD source block"):
        planning.requirements_for(rows, sources)


@pytest.mark.parametrize("mode", ["text", "file"])
@pytest.mark.parametrize("scenario", ["hit", "miss", "reject", "lookup_error", "refine_error", "log_error"])
def test_extraction_cache_consolidation_keeps_fallback_and_file_positions(monkeypatch, mode, scenario):
    from matching_cv.app.services import pipeline_extraction as stage
    from matching_cv.app.schemas.unified_skill_extraction import UnifiedExtractFileResponse

    cached = UnifiedExtractFileResponse(run_id="cached", status="completed")
    live = UnifiedExtractFileResponse(run_id="live", status="completed")
    documents = {"cv_text": "Java candidate experience", "jd_text": "Java job requirements",
                 "cv_filename": "candidate.txt", "jd_filename": "job.txt"}
    lookup = Mock(return_value=(None if scenario == "miss" else cached, "pair", "recording"))
    if scenario == "lookup_error":
        lookup.side_effect = RuntimeError("cache unavailable")
    cache = SimpleNamespace(parse_document=lambda raw, name: raw.decode(), resolve_cached_extraction=lookup)
    refine = Mock(return_value=None if scenario == "reject" else cached)
    if scenario == "refine_error":
        refine.side_effect = ValueError("source rejected")
    monkeypatch.setattr(stage, "refine_cached_pair", refine)
    if scenario == "log_error":
        monkeypatch.setattr(stage.logger, "info", Mock(side_effect=RuntimeError("log unavailable")))
    extractor = SimpleNamespace(extract_unified_from_texts=AsyncMock(return_value=live),
                                extract_unified_from_files=AsyncMock(return_value=live))
    cv = UploadFile(BytesIO(documents["cv_text"].encode()), filename=documents["cv_filename"])
    jd = UploadFile(BytesIO(documents["jd_text"].encode()), filename=documents["jd_filename"])
    files = {"cv_file": cv, "jd_file": jd} if mode == "file" else {"cv_file": None, "jd_file": None}
    result = asyncio.run(stage.PipelineExtractionService(cache, extractor).extract(run_id="test", **files, **documents))
    lookup.assert_called_once_with(**documents)
    hit = scenario in {"hit", "log_error"}
    assert result.unified_response is (cached if hit else live)
    assert result.matched_pair_id == ("pair" if hit else None)
    assert result.cv_text == documents["cv_text"] and result.jd_text == documents["jd_text"]
    assert extractor.extract_unified_from_files.await_count == int(mode == "file" and not hit)
    assert extractor.extract_unified_from_texts.await_count == int(mode == "text" and not hit)
    assert cv.file.tell() == 0 and jd.file.tell() == 0
