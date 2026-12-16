from skill_gap.domain.enums import SemanticAlignment
from skill_gap.domain.models import JobTask, SkillGapResult
from skill_gap.services.task_evidence import (
    IndexedFinding, TaskComparison, TaskComparisons, compare_task_evidence, split_cv_passages,
)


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
                ], needs_verification=["Kiểm tra quy trình replay"],
                   cv_suggestion="  Nêu rõ phần bạn theo dõi và phần do nhóm phụ trách replay thực hiện.  "),
                TaskComparison(task_id="redis", evidence=[
                    IndexedFinding(kind="DEMONSTRATED", statement="Từng vận hành Redis", passage_id=99),
                ]),
            ])

    assert compare_task_evidence(Client(), cv, [result])
    assert kafka.cv_review.status == "PARTIAL"
    assert kafka.cv_review.evidence[0].cv_quote == "Viết consumer Java, theo dõi\nconsumer lag."
    assert kafka.cv_review.needs_verification == ["Kiểm tra quy trình replay"]
    assert kafka.model_dump()["cv_review"]["cv_suggestion"] == "Nêu rõ phần bạn theo dõi và phần do nhóm phụ trách replay thực hiện."
    assert redis.cv_review.status == "UNAVAILABLE"
    assert "cv_suggestion" not in redis.model_dump()["cv_review"]
    assert not redis.cv_review.evidence


def test_cv_suggestions_are_optional_and_only_for_actionable_gaps():
    from skill_gap.services.task_evidence import _verified_review

    finding = IndexedFinding(kind="DEMONSTRATED", statement="Đã viết API đặt hàng", passage_id=1)
    passages = {1: "Đã viết API đặt hàng."}
    complete = TaskComparison(task_id="api", evidence=[finding], cv_suggestion="Thêm kinh nghiệm khác.")
    assert _verified_review(complete, passages).cv_suggestion is None
    gap = "CV chưa nêu cách xử lý yêu cầu trùng."
    for invalid in (None, " ", gap, "x" * 401, "Liên hệ example@example.org"):
        partial = TaskComparison(task_id="api", evidence=[finding], needs_verification=[gap], cv_suggestion=invalid)
        review = _verified_review(partial, passages)
        assert review.status == "PARTIAL" and review.cv_suggestion is None
        assert review.needs_verification == [gap]


def test_split_cv_passages_excludes_contact_header_and_section_headings():
    cv = (
        "NGUYỄN HOÀNG KHANG\n"
        "FULLSTACK DEVELOPER (INTERN)\n"
        "Github | LinkedIn\n"
        "Ho Chi Minh City, Vietnam | nguyenhoangkhq7@gmail.com | +84 385 309 242\n"
        "SUMMARY\n"
        "Aspiring Backend/Fullstack Developer with hands-on experience in Java (Spring Boot).\n"
        "Comfortable\nreading technical documentation in English, with a solid grasp of OOP."
    )
    passages = split_cv_passages(cv)
    assert list(passages.values()) == [
        "Aspiring Backend/Fullstack Developer with hands-on experience in Java (Spring Boot).",
        "Comfortable\nreading technical documentation in English, with a solid grasp of OOP.",
    ]
    assert all("nguyenhoangkhq7@gmail.com" not in p and "SUMMARY" not in p for p in passages.values())


def test_task_evidence_reconciles_missing_skill_when_cv_demonstrates_support():
    cv = "EXPERIENCE\nBuilt REST APIs with Java and Spring Boot."
    task = JobTask(task_id="java-api", required_level=3, evidence_spans=["Build REST APIs with Java."],
                   source_outcomes=["Build REST APIs with Java."])
    result = SkillGapResult(
        jd_skill_id="java", semantic_alignment=SemanticAlignment.MISSING, matched_cv_skill_id=None,
        priority=0.8, required_proficiency=3, candidate_proficiency=1,
        is_substituted=False, gap_magnitude=1, job_tasks=[task],
    )

    class Client:
        def complete(self, prompt, schema):
            return TaskComparisons(tasks=[
                TaskComparison(task_id="java-api", evidence=[
                    IndexedFinding(kind="DEMONSTRATED", statement="Xây dựng REST API bằng Java và Spring Boot", passage_id=1),
                ], needs_verification=["Xác minh quy mô và xử lý lỗi của API"]),
            ])

    assert not compare_task_evidence(Client(), cv, [result])
    assert result.semantic_alignment == SemanticAlignment.PARTIAL
    assert result.cv_evidence_spans == ["Built REST APIs with Java and Spring Boot."]


def test_task_evidence_merges_demonstrated_quotes_into_matched_skill_and_keeps_tech_stack_pipes():
    cv = (
        "PROJECTS\n"
        "Tech Stack: Java | Spring Boot | PostgreSQL\n"
        "• Contributed to database schema discussions."
    )
    passages = split_cv_passages(cv)
    assert any("Tech Stack: Java | Spring Boot | PostgreSQL" in p for p in passages.values())

    task = JobTask(task_id="pg-schema", required_level=2, evidence_spans=["Support database schema changes."],
                   source_outcomes=["Support database schema changes."])
    result = SkillGapResult(
        jd_skill_id="postgresql", semantic_alignment=SemanticAlignment.MATCH, matched_cv_skill_id="postgresql",
        priority=0.2, required_proficiency=2, candidate_proficiency=2,
        is_substituted=False, gap_magnitude=0,
        cv_evidence_spans=["• Databases: MySQL, PostgreSQL, MongoDB"],
        job_tasks=[task],
    )

    class Client:
        def complete(self, prompt, schema):
            return TaskComparisons(tasks=[
                TaskComparison(task_id="pg-schema", evidence=[
                    IndexedFinding(kind="DEMONSTRATED", statement="Thảo luận schema", passage_id=2),
                ], needs_verification=["Xác minh kinh nghiệm thay đổi schema production"]),
            ])

    assert not compare_task_evidence(Client(), cv, [result])
    assert result.cv_evidence_spans == [
        "• Databases: MySQL, PostgreSQL, MongoDB",
        "• Contributed to database schema discussions.",
    ]
