from skill_gap.domain.models import JDParserOutput, JDRequirement
from skill_gap.services.jd_source_coverage import SourceBlockReview, SourceCoverage, apply_jd_coverage, source_blocks
from skill_gap.services.source_checks import source_checks


def test_wrapped_duties_keep_their_named_owner_and_skill_lists_are_not_actions():
    jd = ("Responsibilities\n- PostgreSQL: Review schemas; write ingestion queries; validate duplicates;\n"
          "monitor latency; optimize slow queries; document rollback.\n"
          "- Configure S3 access on the ingestion\nprefix.\nRequirements\n"
          "- At least two years delivering pipelines. Working knowledge of PostgreSQL, S3, and R.")
    catalog = {"postgresql": "PostgreSQL", "optimize-slow-queries": "optimize slow queries", "s3": "S3", "r": "R"}
    pg, access, years, names = blocks = source_blocks(jd)
    assert access.text.endswith("ingestion\nprefix.") and years.text.endswith("pipelines.")
    assert all(jd.startswith(b.text, b.start) for b in blocks)
    outcomes = [part.strip().rstrip(".") for part in pg.text.split(";")]
    reviews = {b.start: SourceBlockReview(start=b.start, kind="SKILL_ONLY") for b in blocks}
    reviews[pg.start] = SourceBlockReview(start=pg.start, kind="TASK", skill_id="optimize-slow-queries", outcomes=outcomes)
    reviews[names.start] = SourceBlockReview(start=names.start, kind="TASK", skill_id="r", outcomes=[names.text])
    parsed = JDParserOutput(requirements=[JDRequirement(jd_skill_id=k, reasoning="test", required_level=2) for k in catalog])
    result = {r.jd_skill_id: r for r in apply_jd_coverage(parsed, SourceCoverage(blocks, reviews, catalog)).requirements}
    assert result["postgresql"].tasks[0].source_outcomes == outcomes and len(outcomes) == 6
    assert not result["r"].tasks and not result["optimize-slow-queries"].tasks


def test_quote_checks_keep_transfer_separate_from_direct_evidence():
    jd = ("### 4. Yêu cầu kỹ thuật\n1. Có kiến thức về xử lý bất đồng bộ trong Java; ưu tiên CompletableFuture.\n"
          "2. Có kiến thức cơ bản về Angular hoặc đã tìm hiểu cách xử lý biểu mẫu trong Angular.\n"
          "3. Có khả năng đọc hiểu tài liệu kỹ thuật bằng tiếng Anh.\n4. Tối thiểu 4 ngày/tuần.")
    cv = "Worked with Java 21 and Spring Boot.\nBuilt forms with React Hook Form.\nEnglish (Technical Reading & Documentation)"
    result = {c.topic: c for c in source_checks(jd, cv)}
    assert result["Xử lý bất đồng bộ trong Java"].status == "NEEDS_VERIFICATION"
    assert result["Xử lý biểu mẫu trong Angular"].status == "TRANSFERABLE"
    assert result["Đọc tài liệu kỹ thuật tiếng Anh"].status == "CV_EVIDENCE"
    assert result["Lịch làm việc"].status == "NEEDS_VERIFICATION"
    assert all(c.jd_quote in jd and (not c.cv_quote or c.cv_quote in cv) for c in result.values())


def test_dockerfile_base_optional_tech_and_split_sql_task():
    jd = ("### 4. Yêu cầu kỹ thuật\n1. Có kiến thức về Dockerfile và các bước xây dựng container image; "
          "ưu tiên ứng viên đã tìm hiểu kỹ thuật multi-stage build.\n"
          "2. Thực hiện thao tác CRUD và viết truy vấn SQL cơ bản.")
    catalog = {"dockerfile": "Dockerfile", "multi-stage-build": "multi-stage build",
               "sql": "SQL", "crud": "CRUD", "unrelated": "Unrelated"}
    blocks = source_blocks(jd)
    reviews = {b.start: SourceBlockReview(start=b.start, kind="SKILL_ONLY") for b in blocks}
    sql = blocks[-1]
    reviews[sql.start] = SourceBlockReview(start=sql.start, kind="TASK", skill_id="jd-source-duties",
                                           outcomes=[sql.text])
    parsed = JDParserOutput(requirements=[JDRequirement(jd_skill_id=k, reasoning="test", required_level=2) for k in catalog])
    skills = {r.jd_skill_id: r for r in apply_jd_coverage(parsed, SourceCoverage(blocks, reviews, catalog)).requirements}
    assert skills["dockerfile"].tasks[0].requirement_kind == "REQUIRED"
    assert "multi-stage" not in skills["dockerfile"].tasks[0].evidence_text
    assert skills["multi-stage-build"].tasks[0].requirement_kind == "OPTIONAL"
    assert skills["sql"].tasks[0].evidence_text == "viết truy vấn SQL cơ bản."
    assert skills["crud"].tasks[0].evidence_text == "Thực hiện thao tác CRUD"
    assert skills["unrelated"].jd_task_coverage is None
    assert "jd-source-duties" not in skills
    for skill in skills.values():
        for task in skill.tasks:
            assert jd.startswith(task.evidence_text, task.source_start)


def test_multi_skill_range_knowledge_requirement_is_not_promoted_to_job_task():
    jd = "Requirements\n- Basic to intermediate knowledge of Java and object-oriented programming (OOP)."
    catalog = {"java": "Java", "oop": "Object-Oriented Programming (OOP)"}
    blocks = source_blocks(jd)
    reviews = {b.start: SourceBlockReview(start=b.start, kind="SKILL_ONLY") for b in blocks}
    parsed = JDParserOutput(requirements=[JDRequirement(jd_skill_id=k, reasoning="test", required_level=2) for k in catalog])
    skills = {r.jd_skill_id: r for r in apply_jd_coverage(parsed, SourceCoverage(blocks, reviews, catalog)).requirements}
    assert not skills["java"].tasks
    assert not skills["oop"].tasks
