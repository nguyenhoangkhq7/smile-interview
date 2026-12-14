import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from skill_gap.domain.enums import RichnessLabel, SkillType
from skill_gap.domain.models import ExtractedCVSkill, ExtractedJDSkill, SpanMapping, SpanRichness
from skill_gap.services.jd_source_coverage import (
    JDSourceAudit,
    SkillLevelEstimate,
    SourceBlockReview,
    parse_jd_requirements,
    source_blocks,
)
from skill_gap.services.proficiency_estimator import ProficiencyEstimator, SpanAnalysisList


@pytest.mark.parametrize("quote", ["", "Invented SQL responsibility"])
def test_ungrounded_outcome_marks_incomplete_or_repaired(quote):
    jd = "Requirements:\n- Optimize SQL queries for reporting"
    blocks = source_blocks(jd)
    llm = Mock()
    llm.complete.side_effect = [
        JDSourceAudit(
            blocks=[SourceBlockReview(start=blocks[0].start, kind="TASK", skill_id="sql", outcomes=[quote])],
            skill_levels=[SkillLevelEstimate(jd_skill_id="sql", required_level=4.0)],
        ),
        JDSourceAudit(blocks=[], skill_levels=[SkillLevelEstimate(jd_skill_id="sql", required_level=4.0)]),
    ]
    skill = ExtractedJDSkill(skill_id="sql", type=SkillType.EXPLICIT, evidence_spans=["Optimize SQL queries for reporting"])
    result = parse_jd_requirements(llm, jd, [skill], blocks=blocks)
    # Deterministic repair guarantees verbatim grounded outcome instead of ungrounded quote.
    assert result.requirements[0].tasks[0].source_outcomes == ["Optimize SQL queries for reporting"]


def test_grounded_optional_task_retains_required_depth_and_stable_id():
    jd = "Nice to have:\n- Tune complex SQL queries at production scale"
    blocks = source_blocks(jd)
    audit = JDSourceAudit(
        blocks=[
            SourceBlockReview(
                start=blocks[0].start,
                kind="TASK",
                skill_id="sql",
                outcomes=["Tune complex SQL queries at production scale"],
                requirement_kind="OPTIONAL",
            )
        ],
        skill_levels=[SkillLevelEstimate(jd_skill_id="sql", required_level=4.0)],
    )
    llm = Mock()
    llm.complete.return_value = audit
    skill = ExtractedJDSkill(skill_id="sql", type=SkillType.EXPLICIT, evidence_spans=[jd])

    first = parse_jd_requirements(llm, jd, [skill], blocks=blocks)
    second = parse_jd_requirements(llm, jd, [skill], blocks=blocks)
    assert not first.degraded
    assert not second.degraded
    assert first.requirements[0].tasks[0].required_level == 4.0
    assert first.requirements[0].tasks[0].requirement_kind == "OPTIONAL"
    assert first.requirements[0].tasks[0].task_id == second.requirements[0].tasks[0].task_id


def test_missing_richness_results_are_tracked_as_degraded():
    llm = Mock()
    llm.complete.return_value = SpanAnalysisList(analyses=[])
    estimator = ProficiencyEstimator(llm)
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, evidence_spans=["Applied SQL in project"])
    values = estimator.estimate_batch([skill], [SpanMapping(span=skill.evidence_spans[0], job_id="job")], [])
    assert values[0].degraded
    assert "richness_analysis_fallback" in values[0].flags


def test_richness_recovers_only_missing_spans_and_retains_original_quotes():
    first = "Optimized SQL\nqueries in production"
    second = "Benchmarked the indexing change at peak traffic"
    llm = Mock()
    llm.complete.side_effect = [
        SpanAnalysisList(analyses=[
            SpanRichness(span="Optimized SQL queries in production", richness_label=RichnessLabel.RICH_CONTEXT),
            SpanRichness(span="span_99", richness_label=RichnessLabel.LIST_ONLY),
        ]),
        SpanAnalysisList(analyses=[
            SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT),
        ]),
    ]
    estimator = ProficiencyEstimator(llm)
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, evidence_spans=[first, second])
    mappings = [SpanMapping(span=span, job_id="job") for span in skill.evidence_spans]

    result, = estimator.estimate_batch([skill], mappings, [])

    assert not result.degraded
    assert result.c_evidence == 1
    assert [json.loads(call.args[0].split("Spans:\n", 1)[1]) for call in llm.complete.call_args_list] == [
        {"span_1": first, "span_2": second},
        {"span_1": second},
    ]


def test_richness_cache_is_request_scoped_and_never_leaks_across_candidates():
    llm = Mock()
    llm.complete.side_effect = [
        SpanAnalysisList(analyses=[]),
        SpanAnalysisList(analyses=[]),
        SpanAnalysisList(analyses=[SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT)]),
    ]
    estimator = ProficiencyEstimator(llm)
    quote = "Optimized SQL queries in production"
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, evidence_spans=[quote])
    mappings = [SpanMapping(span=quote, job_id="job")]

    before, = estimator.estimate_batch([skill], mappings, [])
    after, = estimator.estimate_batch([skill], mappings, [])

    assert before.degraded
    assert not after.degraded
    assert after.c_evidence == 1


def test_compiled_skill_gap_dspy_artifacts_match_manifest_and_id_mapped_schema():
    comp_dir = Path(__file__).parents[1] / "skill_gap/compiled_modules"
    manifest = json.loads((comp_dir / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["files"]) == {
        "job_extractor.json",
        "span_mapper.json",
        "jd_auditor.json",
        "span_richness.json",
        "task_evidence.json",
    }
    rich_demos = json.loads((comp_dir / "span_richness.json").read_text(encoding="utf-8"))["analyze"]["demos"]
    assert rich_demos
    for demo in rich_demos:
        parsed_input = json.loads(demo["spans_text"])
        assert all(entry["span"] in parsed_input for entry in demo["analyses"])
        assert all("modifier_score" not in entry for entry in demo["analyses"])


def test_settings_yaml_loads_milestones_under_normalization():
    from skill_gap.adapters.config import load_config

    cfg = load_config()
    assert cfg.normalization.milestones_months == {0: 1.0, 6: 2.0, 18: 3.0, 36: 4.0, 60: 5.0}


def test_reconcile_task_evidence_updates_gap_and_priority_when_upgrading_missing():
    from skill_gap.domain.enums import SemanticAlignment
    from skill_gap.domain.models import JobTask, SkillGapResult, TaskCvFinding, TaskEvidenceReview
    from skill_gap.services.task_evidence import reconcile_task_evidence_alignment

    task = JobTask(
        task_id="t1",
        evidence_spans=["Build Redis cache"],
        required_level=3.0,
        source_outcomes=["Build Redis cache"],
        cv_review=TaskEvidenceReview(
            status="PARTIAL",
            evidence=[TaskCvFinding(kind="DEMONSTRATED", statement="Used Redis", cv_quote="Cached session in Redis")],
            needs_verification=["TTL strategy"],
        ),
    )
    row = SkillGapResult(
        jd_skill_id="redis",
        semantic_alignment=SemanticAlignment.MISSING,
        matched_cv_skill_id=None,
        is_substituted=False,
        gap_magnitude=1.0,
        priority=0.3,
        required_proficiency=3.0,
        candidate_proficiency=2.0,
        importance_weight=0.5,
        job_tasks=[task],
    )

    reconcile_task_evidence_alignment([row])

    assert row.semantic_alignment == SemanticAlignment.PARTIAL
    assert row.is_substituted is True
    assert row.gap_magnitude == pytest.approx((3.0 - 0.5 * 2.0) / 4.0)
    assert row.priority == pytest.approx(0.5 * (3.0 / 5.0) * row.gap_magnitude)
    assert "Cached session in Redis" in row.cv_evidence_spans
