"""test_pipeline_integration.py — End-to-end verification of LangGraph-free SkillGapWorkflow."""

from skill_gap.adapters.config import AppConfig
from skill_gap.domain.enums import RichnessLabel, SemanticAlignment, SeniorityLevel
from skill_gap.domain.models import (
    ExtractedCVSkill,
    ExtractedJDSkill,
    JobBlock,
    MatchResult,
    SpanMapping,
    SpanRichness,
)
from skill_gap.graph.workflow import SkillGapWorkflow
from skill_gap.services.jd_source_coverage import JDSourceAudit, SkillLevelEstimate, SourceBlockReview, source_blocks
from skill_gap.services.proficiency_estimator import SpanAnalysisList
from skill_gap.services.resume_segmenter import JobBlockExtraction, SpanMappingExtraction

JD_TEXT = (
    "Requirements:\n"
    "- 3+ years of experience with RabbitMQ or similar message queue systems\n"
    "- Strong Java backend optimization\n"
    "Nice to have:\n"
    "- Deployment experience on AWS\n"
)

MOCK_CV_SKILLS = [
    {
        "skill_id": "kafka",
        "type": "implicit",
        "evidence_spans": [
            "Xây dựng hệ thống message queue với Kafka phục vụ 1M event/ngày",
            "Kỹ năng: Kafka, RabbitMQ, Redis",
        ],
    },
    {
        "skill_id": "java",
        "type": "explicit",
        "evidence_spans": [
            "Lập trình backend bằng Java Spring Boot trong 2 năm",
            "Proficient in Java Core",
        ],
    },
    {
        "skill_id": "react",
        "type": "explicit",
        "evidence_spans": ["React, Vue, Angular"],
    },
]

MOCK_JD_SKILLS = [
    {
        "skill_id": "rabbitmq",
        "type": "explicit",
        "evidence_spans": ["3+ years of experience with RabbitMQ or similar message queue systems"],
    },
    {
        "skill_id": "java",
        "type": "explicit",
        "evidence_spans": ["Strong Java backend optimization"],
    },
    {
        "skill_id": "aws",
        "type": "explicit",
        "evidence_spans": ["Deployment experience on AWS"],
    },
]

MOCK_MATCH_RESULTS = [
    {"jd_skill_id": "rabbitmq", "w_j": 0.25, "matched_cv_skill_id": "kafka", "soft_match": 0.78},
    {"jd_skill_id": "java", "w_j": 0.40, "matched_cv_skill_id": "java", "soft_match": 1.0},
    {"jd_skill_id": "aws", "w_j": 0.15, "matched_cv_skill_id": "react", "soft_match": 0.1},
]


class MockIntegrationLLM:
    def complete(self, prompt: str, schema):
        name = schema.__name__
        if name == "JobBlockExtraction":
            return JobBlockExtraction(job_blocks=[
                JobBlock(
                    job_id="job_1",
                    title="Dev",
                    seniority_level=SeniorityLevel.MID,
                    start_date="2020-01",
                    end_date="2023-01",
                    raw_text="did things",
                )
            ])
        if name == "SpanMappingExtraction":
            return SpanMappingExtraction(span_mappings=[
                SpanMapping(span="Xây dựng hệ thống message queue với Kafka phục vụ 1M event/ngày", job_id="job_1"),
                SpanMapping(span="Lập trình backend bằng Java Spring Boot trong 2 năm", job_id="job_1"),
            ])
        if name == "JDSourceAudit":
            blocks = source_blocks(JD_TEXT)
            return JDSourceAudit(
                blocks=[
                    SourceBlockReview(start=blocks[0].start, kind="SKILL_ONLY", skill_id="rabbitmq"),
                    SourceBlockReview(start=blocks[1].start, kind="SKILL_ONLY", skill_id="java"),
                    SourceBlockReview(start=blocks[2].start, kind="SKILL_ONLY", skill_id="aws", requirement_kind="OPTIONAL"),
                ],
                skill_levels=[
                    SkillLevelEstimate(jd_skill_id="rabbitmq", required_level=4.0),
                    SkillLevelEstimate(jd_skill_id="java", required_level=3.0),
                    SkillLevelEstimate(jd_skill_id="aws", required_level=2.0),
                ],
            )
        if name == "SpanAnalysisList":
            return SpanAnalysisList(analyses=[
                SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT),
                SpanRichness(span="span_2", richness_label=RichnessLabel.RICH_CONTEXT),
            ])
        raise ValueError(f"Unknown schema: {name}")


def test_pipeline_integration():
    config = AppConfig(reference_date="2024-06-01")
    workflow = SkillGapWorkflow(llm_client=MockIntegrationLLM(), config=config)

    cv_skills = [ExtractedCVSkill(**s) for s in MOCK_CV_SKILLS]
    jd_skills = [ExtractedJDSkill(**s) for s in MOCK_JD_SKILLS]
    matches = [MatchResult(**m) for m in MOCK_MATCH_RESULTS]

    results, report = workflow.run_pipeline_with_report(
        cv_text="Dummy CV text with 2020 and 2023",
        jd_text=JD_TEXT,
        cv_skills=cv_skills,
        jd_skills=jd_skills,
        match_results=matches,
    )

    assert len(results) == 3
    assert not report.degraded
    res_map = {r.jd_skill_id: r for r in results}

    assert res_map["java"].semantic_alignment == SemanticAlignment.MATCH
    assert res_map["java"].gap_magnitude == 0.0

    assert res_map["rabbitmq"].semantic_alignment == SemanticAlignment.PARTIAL
    assert res_map["rabbitmq"].is_substituted is True
    assert res_map["rabbitmq"].gap_magnitude > 0.0

    assert res_map["aws"].semantic_alignment == SemanticAlignment.MISSING
    assert res_map["aws"].gap_magnitude == 1.0
    assert res_map["aws"].importance_weight == 0.0  # purely optional skill zeroed
