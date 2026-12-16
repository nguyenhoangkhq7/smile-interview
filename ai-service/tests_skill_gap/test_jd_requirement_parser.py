from skill_gap.domain.enums import SkillType
from skill_gap.domain.models import ExtractedJDSkill
from skill_gap.services.jd_source_coverage import (
    JDSourceAudit,
    SkillLevelEstimate,
    SourceBlockReview,
    parse_jd_requirements,
    source_blocks,
)


class MockAuditLLM:
    def __init__(self, expected: JDSourceAudit):
        self.expected = expected
        self.call_count = 0

    def complete(self, prompt: str, schema):
        self.call_count += 1
        if schema.__name__ == "JDSourceAudit":
            return self.expected
        raise ValueError("Unexpected schema requested")


def test_single_pass_jd_parser_calibrates_levels_and_tasks():
    jd_text = (
        "Requirements:\n"
        "- 3+ years of experience with RabbitMQ\n"
        "Nice to have:\n"
        "- Basic familiarity with AWS\n"
    )
    blocks = source_blocks(jd_text)
    mock_output = JDSourceAudit(
        blocks=[
            SourceBlockReview(start=blocks[0].start, kind="SKILL_ONLY", skill_id="rabbitmq", outcomes=[]),
            SourceBlockReview(start=blocks[1].start, kind="SKILL_ONLY", skill_id="aws", outcomes=[]),
        ],
        skill_levels=[
            SkillLevelEstimate(jd_skill_id="rabbitmq", required_level=4.0),
            SkillLevelEstimate(jd_skill_id="aws", required_level=2.0),
        ],
    )
    mock_llm = MockAuditLLM(mock_output)
    jd_skills = [
        ExtractedJDSkill(skill_id="rabbitmq", type=SkillType.EXPLICIT, evidence_spans=["3+ years of experience with RabbitMQ"]),
        ExtractedJDSkill(skill_id="aws", type=SkillType.EXPLICIT, evidence_spans=["Basic familiarity with AWS"]),
    ]

    result = parse_jd_requirements(mock_llm, jd_text, jd_skills, blocks=blocks)

    assert mock_llm.call_count == 1
    assert not result.degraded
    assert len(result.requirements) == 2
    assert result.requirements[0].jd_skill_id == "rabbitmq"
    assert result.requirements[0].required_level == 4.0
    assert result.requirements[1].jd_skill_id == "aws"
    assert result.requirements[1].required_level == 2.0


def test_single_pass_jd_parser_empty_skills():
    mock_llm = MockAuditLLM(JDSourceAudit(blocks=[]))
    result = parse_jd_requirements(mock_llm, "Company intro", [])
    assert result.requirements == []
