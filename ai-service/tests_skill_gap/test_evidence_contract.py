import json
from unittest.mock import Mock

import pytest

from skill_gap.domain.models import (
    ExtractedCVSkill, ExtractedJDSkill, JDParserOutput, JDRequirement, JobTask, SpanMapping, SpanRichness,
)
from skill_gap.domain.enums import RichnessLabel, SkillType
from skill_gap.services.jd_requirement_parser import JDRequirementParser
from skill_gap.services.proficiency_estimator import ProficiencyEstimator, SpanAnalysisList


@pytest.mark.parametrize("quote", ["", "Invented SQL responsibility"])
def test_ungrounded_task_marks_c2_degraded(quote):
    llm = Mock()
    llm.complete.return_value = JDParserOutput(requirements=[JDRequirement(
        jd_skill_id="sql", required_level=4, reasoning="task complexity",
        tasks=[JobTask(required_level=4, evidence_spans=[quote])],
    )])
    skill = ExtractedJDSkill(skill_id="sql", type=SkillType.EXPLICIT, confidence=1, evidence_spans=["Optimize SQL"])
    result = JDRequirementParser(llm).parse("Optimize SQL", [skill])
    assert result.degraded
    assert result.requirements[0].tasks == []


def test_grounded_optional_task_retains_required_depth_and_stable_id():
    llm = Mock()
    quotes = ["Advanced SQL optimization is a plus", "Tune complex queries at production scale"]
    task = JobTask(required_level=4, evidence_spans=quotes, requirement_kind="OPTIONAL")
    legacy_task = JobTask.model_validate({
        **task.model_dump(), "evidence_spans": list(reversed(quotes)), "description": "Optimize SQL",
    })
    llm.complete.side_effect = [
        JDParserOutput(requirements=[JDRequirement(
            jd_skill_id="sql", required_level=4, reasoning="advanced optimization", tasks=[item],
        )])
        for item in (task, legacy_task)
    ]
    text = "\n".join(quotes)
    skill = ExtractedJDSkill(skill_id="sql", type=SkillType.EXPLICIT, confidence=1, evidence_spans=[text])
    parser = JDRequirementParser(llm)
    first, second = parser.parse(text, [skill]), parser.parse(text, [skill])
    assert not first.degraded
    assert not second.degraded
    assert first.requirements[0].tasks[0].required_level == 4
    assert "description" not in second.requirements[0].tasks[0].model_dump()
    assert first.requirements[0].tasks[0].task_id == second.requirements[0].tasks[0].task_id


def test_missing_richness_results_are_tracked_as_degraded():
    llm = Mock()
    llm.complete.return_value = SpanAnalysisList(analyses=[])
    estimator = ProficiencyEstimator(llm)
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, confidence=1, evidence_spans=["Applied SQL in project"])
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
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, confidence=1, evidence_spans=[first, second])
    mappings = [SpanMapping(span=span, job_id="job") for span in skill.evidence_spans]

    result, = estimator.estimate_batch([skill], mappings, [])

    assert not result.degraded
    assert result.c_evidence == 1
    assert [json.loads(call.args[0].split("Spans:\n", 1)[1]) for call in llm.complete.call_args_list] == [
        {"span_1": first, "span_2": second}, {"span_1": second},
    ]


def test_richness_fallback_is_retried_on_a_new_analysis():
    llm = Mock()
    llm.complete.side_effect = [
        SpanAnalysisList(analyses=[]),
        SpanAnalysisList(analyses=[]),
        SpanAnalysisList(analyses=[
            SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT),
        ]),
    ]
    estimator = ProficiencyEstimator(llm)
    quote = "Optimized SQL queries in production"
    skill = ExtractedCVSkill(skill_id="sql", type=SkillType.EXPLICIT, confidence=1, evidence_spans=[quote])
    mappings = [SpanMapping(span=quote, job_id="job")]

    before, = estimator.estimate_batch([skill], mappings, [])
    after, = estimator.estimate_batch([skill], mappings, [])

    assert before.degraded
    assert not after.degraded
    assert after.c_evidence == 1


def test_runtime_jd_demos_ground_tasks_and_preserve_optional_complexity():
    import json
    from pathlib import Path
    path = Path(__file__).parents[1] / "skill_gap/compiled_modules/jd_parser.json"
    demos = json.loads(path.read_text(encoding="utf-8"))["parse_jd.predict"]["demos"]
    tasks = [(task, demo["jd_text"]) for demo in demos for req in demo["requirements"] for task in req["tasks"]]
    assert tasks
    assert all("description" not in task for task, _ in tasks)
    assert all(quote and quote in jd for task, jd in tasks for quote in task["evidence_spans"])
    assert any(task["requirement_kind"] == "OPTIONAL" and task["required_level"] == 4 for task, _ in tasks)
