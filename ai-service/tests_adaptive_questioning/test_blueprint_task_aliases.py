from adaptive_questioning.evidence.models import InterviewSkill
from adaptive_questioning.evidence.planning import covered_skill_aliases, requirements_for
from skill_gap.domain.models import JobTask, TaskEvidenceReview


def test_task_aliases_collapse_only_fully_covered_skills():
    duty = "PostgreSQL: chẩn đoán truy vấn chậm bằng EXPLAIN ANALYZE."
    skills = [
        InterviewSkill(jd_skill_id="postgresql", required_proficiency=4, job_tasks=[
            JobTask(required_level=4, evidence_spans=[duty], task_id="slow-query",
                    cv_review=TaskEvidenceReview(status="NEEDS_VERIFICATION")),
        ]),
        InterviewSkill(jd_skill_id="explain", required_proficiency=3,
                       jd_evidence_spans=[duty, "3 năm với EXPLAIN."]),
        InterviewSkill(jd_skill_id="sql", required_proficiency=3,
                       jd_evidence_spans=[duty, "Viết truy vấn báo cáo đúng kết quả."]),
    ]
    assert covered_skill_aliases(skills) == {"explain": "postgresql"}
    assert set(requirements_for(skills)) == {"postgresql:slow-query", "sql:inferred"}
