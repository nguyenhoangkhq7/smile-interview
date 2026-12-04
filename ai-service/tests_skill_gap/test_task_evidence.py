from skill_gap.domain.models import JobTask, SkillGapResult
from skill_gap.services.task_evidence import IndexedFinding, TaskComparison, TaskComparisons, compare_task_evidence


def test_task_comparison_keeps_only_source_grounded_evidence_and_marks_incomplete_review():
    cv = "Viết consumer Java, theo dõi\nconsumer lag. Cách replay do nhóm khác phụ trách."
    kafka = JobTask(task_id="kafka", required_level=4, evidence_spans=["Thiết kế consumer Kafka."],
                    source_outcomes=["Thiết kế consumer Kafka."])
    redis = JobTask(task_id="redis", required_level=4, evidence_spans=["Thiết kế cache Redis."],
                    source_outcomes=["Thiết kế cache Redis."])
    result = SkillGapResult(
        jd_skill_id="kafka", semantic_alignment="MATCH", matched_cv_skill_id="kafka",
        priority=0, required_proficiency=4, candidate_proficiency=4,
        is_substituted=False, gap_magnitude=0, job_tasks=[kafka, redis],
    )

    class Client:
        def complete(self, prompt, schema):
            return TaskComparisons(tasks=[
                TaskComparison(task_id="kafka", evidence=[
                    IndexedFinding(kind="DEMONSTRATED", statement="Theo dõi consumer lag", passage_id=1),
                    IndexedFinding(kind="LIMITATION", statement="Nhóm khác phụ trách replay", passage_id=2),
                ], needs_verification=["Kiểm tra quy trình replay"]),
                TaskComparison(task_id="redis", evidence=[
                    IndexedFinding(kind="DEMONSTRATED", statement="Từng vận hành Redis", passage_id=99),
                ]),
            ])

    assert compare_task_evidence(Client(), cv, [result])
    assert kafka.cv_review.status == "PARTIAL"
    assert kafka.cv_review.evidence[0].cv_quote == "Viết consumer Java, theo dõi\nconsumer lag."
    assert kafka.cv_review.needs_verification == ["Kiểm tra quy trình replay"]
    assert redis.cv_review.status == "UNAVAILABLE"
    assert not redis.cv_review.evidence
