"""Keep native allocation reductions local and preserve legacy data paths."""
from copy import deepcopy
from enum import Enum
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from adaptive_questioning.evidence import depth, planning
from adaptive_questioning.evidence.models import InterviewSkill, VerificationSources
from matching_cv.app.services import standardized_output_builder as output
from matching_cv.tests.test_module1_output import context
from tests_skill_gap.test_pipeline_round3_contracts import matching_case


@pytest.mark.parametrize("diagnostics", [False, True])
def test_below_threshold_audit_does_not_change_native_rows(matching_case, diagnostics):
    graph, stage = matching_case
    rows, details = output._build_skill_gap(
        graph, stage, ["postgresql", "docker", "kafka"], 0.95,
        enable_directed_hierarchy_soft_match=False, include_diagnostics=diagnostics,
    )
    docker = next(row for row in rows if row.jd_skill_id == "docker")
    detail = next(item for item in details if item["jd_skill_id"] == "docker")
    assert docker.matched_cv_skill_id is None and docker.soft_match is None
    assert detail["match_type"] == "no_match"
    if diagnostics:
        assert detail["best_below_threshold"]["cv_skill_id"] == "kubernetes"
        assert detail["best_below_threshold"]["cosine"] == 0.9
    else:
        assert set(detail) == {"jd_skill_id", "match_type"}


@pytest.mark.parametrize(("header", "kind"), [("", "UNSPECIFIED"), ("Requirements:\n", "REQUIRED"), ("Nice to have:\n", "OPTIONAL")])
def test_depth_scoping_reuses_only_exact_source_strings_per_preparation(monkeypatch, header, kind):
    span = "Có kiến thức về Java và SQL."
    document = header + span
    skills = [InterviewSkill(jd_skill_id=name.lower(), jd_skill_name=name, required_proficiency=2,
                             jd_evidence_spans=[span]) for name in ("Java", "SQL")]
    spy = Mock(wraps=planning.source_blocks)
    monkeypatch.setattr(planning, "source_blocks", spy)
    original_scope = Mock(wraps=depth.source_blocks)
    monkeypatch.setattr(depth, "source_blocks", original_scope)
    sources = VerificationSources(jd_document=document)
    result = planning.requirements_for(skills, sources)
    assert all(req["requirement_kind"] == kind for req in result.values())
    assert all(req["jd_skill_depth"] == 1 and req["description"] == span for req in result.values())
    assert [call.args[0] for call in spy.call_args_list] == ([document, span] if header else [span])
    original_scope.assert_not_called()
    assert planning.requirements_for(skills, sources) == result
    assert spy.call_count == (4 if header else 2)
    standalone = deepcopy(result["java:inferred"])
    depth.scope_skill_requirement(standalone, "Java")
    original_scope.assert_called_once_with(span)


@pytest.mark.parametrize("with_enum", [False, True])
def test_native_importance_is_lazy_shared_and_never_reused_across_calls(monkeypatch, with_enum):
    class Status(str, Enum):
        SUCCESS = "SUCCESS"

    ctx = context.__wrapped__()
    if with_enum:
        ctx.skill_importance_output["status"] = Status.SUCCESS
    lookup_type = output.ImportanceLookup
    spy = Mock(wraps=lookup_type)
    monkeypatch.setattr(output, "ImportanceLookup", spy)
    shared = output._output_importance(ctx.skill_importance_output)
    assert shared is not None
    spy.assert_not_called()
    first = output.build_module1_output(ctx)
    assert spy.call_count == 1
    assert first.match_results[0].w_j == 0.91
    ctx.skill_importance_output["records"][0]["weight"] = 0.4
    second = output.build_module1_output(ctx)
    assert spy.call_count == 2
    assert second.match_results[0].w_j == 0.4


def test_one_shot_importance_records_keep_the_legacy_lookup_path(monkeypatch):
    class OneShot:
        def __init__(self, rows):
            self.rows = iter(rows)
            self.iterations = 0

        def __iter__(self):
            self.iterations += 1
            return self.rows

    ctx = context.__wrapped__()
    expected = output.build_module1_output(deepcopy(ctx))
    records = OneShot(ctx.skill_importance_output["records"])
    ctx.skill_importance_output["records"] = records
    assert output._output_importance(ctx.skill_importance_output) is None
    assert records.iterations == 0
    spy = Mock(wraps=output.ImportanceLookup)
    monkeypatch.setattr(output, "ImportanceLookup", spy)
    assert output.build_module1_output(ctx) == expected
    assert spy.call_count == records.iterations == 2


def test_custom_enum_value_is_not_evaluated_by_the_reuse_guard():
    calls = []

    class Status(str, Enum):
        SUCCESS = "SUCCESS"

        @property
        def value(self):
            calls.append("read")
            return "SUCCESS"

    assert output._output_importance({"status": Status.SUCCESS, "records": []}) is None
    assert calls == []


def test_importance_is_built_after_both_document_extractions(monkeypatch):
    events = []
    extract = output.ExtractionDataAdapter.extract_active_skills
    lookup = output.ImportanceLookup

    def extract_with_order(document, **kwargs):
        events.append(document.document_type)
        return extract(document, **kwargs)

    def lookup_with_order(payload):
        events.append("lookup")
        return lookup(payload)

    monkeypatch.setattr(output.ExtractionDataAdapter, "extract_active_skills", extract_with_order)
    monkeypatch.setattr(output, "ImportanceLookup", lookup_with_order)
    output.build_module1_output(context.__wrapped__())
    assert events == ["CV", "JD", "lookup"]


@pytest.mark.parametrize("value", [SimpleNamespace(records=[]), {"records": (1, 2)}, {"records": [SimpleNamespace(skill_id="java")]},
                                    {"status": object(), "records": []}, {"records": [{"weight": object()}]},
                                    {"records": [], "excluded_records": iter([])}])
def test_custom_importance_values_are_not_coalesced(value):
    assert output._output_importance(value) is None
