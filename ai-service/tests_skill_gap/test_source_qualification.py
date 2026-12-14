import unittest

from matching_cv.app.services.source_competency_recovery import recover_engineering_competencies
from matching_cv.app.services.resume_evidence_matching import apply_resume_evidence
from matching_cv.app.schemas.standardized_output import ProficiencySkill
from matching_cv.app.eligibility.models import Education, Study
from matching_cv.app.eligibility.rules import education
from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill
from skill_gap.domain.models import JD_DUTIES_SKILL_ID, ExtractedJDSkill, JDParserOutput, JDRequirement, MatchResult
from skill_gap.services.jd_source_coverage import (
    SourceBlockReview, SourceCoverage, apply_jd_coverage, optional_skill_ids, source_blocks,
)


class SourceQualificationTest(unittest.TestCase):
    def test_task_without_skill_owner_keeps_source_as_a_jd_duty(self):
        jd = "Responsibilities:\n- Monitor service availability."
        block, = source_blocks(jd)
        review = SourceBlockReview(start=block.start, kind="TASK", outcomes=[block.text])
        coverage = SourceCoverage([block], {block.start: review}, {"sql": "SQL"})
        skill = ExtractedJDSkill(skill_id="sql", type="explicit", evidence_spans=[])
        result = apply_jd_coverage([skill], coverage)
        sql, duties = result.requirements
        self.assertFalse(sql.tasks)
        self.assertEqual(duties.jd_skill_id, JD_DUTIES_SKILL_ID)
        self.assertEqual(duties.tasks[0].source_outcomes, [block.text])
        self.assertEqual(duties.tasks[0].source_start, jd.index(block.text))

    def test_scope_owned_by_another_team_is_excluded(self):
        jd = ("Yêu cầu bắt buộc\nAWS CloudWatch: thiết lập cảnh báo.\n"
              "Điểm cộng\nProduction Kubernetes do nhóm nền tảng phụ trách.")
        blocks = source_blocks(jd)
        names = {"aws-cloudwatch": "AWS CloudWatch", "kubernetes": "Kubernetes"}
        parsed = JDParserOutput(requirements=[
            JDRequirement(jd_skill_id=id, required_level=3)
            for id in names
        ])
        coverage = SourceCoverage(blocks, {
            block.start: SourceBlockReview(start=block.start, kind="TASK", outcomes=[block.text])
            for block in blocks
        }, names)
        results = {item.jd_skill_id: item.tasks for item in apply_jd_coverage(parsed, coverage).requirements}
        assert not results["kubernetes"]
        assert results["aws-cloudwatch"]
        for task in results["aws-cloudwatch"]:
            assert jd.startswith(task.evidence_text, task.source_start)

    def test_wrapped_labeled_duty_keeps_its_subject_and_conditions(self):
        paragraph = ("Redis: chọn cơ chế làm mới sau khi cập nhật\nnguồn dữ liệu và kiểm soát tải "
                     "dồn vào PostgreSQL khi cache hết\nhạn hàng loạt.")
        jd = "Yêu cầu bắt buộc (tiếp theo)\n" + paragraph + "\nĐiểm cộng\nTerraform."
        duty, optional = source_blocks(jd)
        self.assertEqual((duty.text, duty.kind), (paragraph, "REQUIRED"))
        self.assertEqual(optional.kind, "OPTIONAL")
        self.assertTrue(jd.startswith(duty.text, duty.start))

    def test_demonstrated_index_and_explicit_version_restore_matches(self):
        cv = "Experience\nBuilt a composite index for order history. Used Java 17 in production."
        names = {"index": "index", "java-17": "Java 17", "java-21": "Java 21"}
        jd = {key: ProficiencySkill(skill_id=key, skill_name=name, type="explicit") for key, name in names.items()}
        matches = [MatchResult(jd_skill_id=key, matched_cv_skill_id="none", soft_match=0, w_j=1) for key in jd]
        java = ProficiencySkill(skill_id="java", skill_name="Java", type="explicit")
        _, resolved = apply_resume_evidence(cv, {"java": java}, jd, matches)
        self.assertEqual([item.matched_cv_skill_id for item in resolved], ["index", "java-17", "none"])

    def test_named_backend_mechanisms_keep_their_own_evidence(self):
        clauses = ("Thiết kế idempotency cho API.\nDuy trì cache Redis với TTL và invalidation.\n"
                   "Thử partition key và commit offset trong Kafka lab.")
        for side, header in (("JD", "TRÁCH NHIỆM"), ("CV", "DỰ ÁN")):
            with self.subTest(side=side):
                text = f"{header}\n{clauses}"
                found = {s.skill_id: s for s in recover_engineering_competencies([], text, side)}
                for key in ("ttl", "invalidation", "idempotency", "partition-key", "commit-offset"):
                    evidence = found[key].evidences[0]
                    self.assertEqual(text[evidence.start:evidence.end], evidence.sentence)

    def test_workshop_is_partial_and_a_measured_query_improvement_has_direct_evidence(self):
        cv = ("Experience\n- Reduced p95 query time from 2.4 seconds to 610 ms using EXPLAIN ANALYZE.\n"
              "- Built a nightly batch job that loaded events from storage into the database.\n"
              "Projects\nKafka exposure through a\nworkshop only.")
        names = {"kafka": "Kafka", "batch-data-pipeline": "batch data pipeline", "optimize-slow-queries": "optimize slow queries"}
        skills = {k: ProficiencySkill(skill_id=k, skill_name=v, type="explicit", evidence_spans=[v]) for k, v in names.items()}
        matches = [MatchResult(jd_skill_id=k, matched_cv_skill_id="none", soft_match=0, w_j=1) for k in names]
        recovered, resolved = apply_resume_evidence(cv, {}, skills, matches)
        self.assertEqual(set(recovered), set(skills))
        self.assertFalse(resolved[0].has_verified_equivalence)
        for item in resolved:
            self.assertGreater(item.soft_match, 0)
            self.assertIn(recovered[item.jd_skill_id].evidence_spans[0], cv)

    def test_preserves_markdown_sections_and_raw_offsets(self):
        jd = ("### 4. Yêu cầu kỹ thuật\r\n**4.1. Kiến thức nền tảng**\r\n"
              "1. Có kiến thức về Java; ưu tiên CompletableFuture.\r\n"
              "2. Sử dụng hệ thống quản lý phiên bản phân tán.\r\n"
              "### 7. Hồ sơ ứng tuyển\r\nỨng viên gửi CV.")
        blocks = source_blocks(jd)
        self.assertEqual([b.kind for b in blocks], ["REQUIRED", "OPTIONAL", "REQUIRED", "UNSPECIFIED"])
        for block in blocks:
            self.assertTrue(jd.startswith(block.text, block.start))
        skills = [ExtractedJDSkill(skill_id=s.lower(), skill_name=s, type="explicit", evidence_spans=[])
                  for s in ("Java", "CompletableFuture")]
        self.assertEqual(optional_skill_ids(jd, skills), {"completablefuture"})
        self.assertIn("distributed-version-control",
                      {s.skill_id for s in recover_engineering_competencies([], jd, "JD")})

    def test_coursework_confirms_named_subjects(self):
        cv = "EDUCATION\n• Relevant Coursework: Data Structures & Algorithms"
        recovered = recover_engineering_competencies([], cv, "CV")
        self.assertEqual({s.skill_id for s in recovered}, {"algorithms", "data-structures"})

    def test_schema_discussion_alone_does_not_establish_query_optimization(self):
        jd_id = normalize_canonical_skill("tối-ưu-truy-vấn-sql")
        self.assertEqual(jd_id, "query-optimization")
        cv = "Contributed to database schema discussions."
        matched = ProficiencySkill(skill_id="database-schema", type="explicit", evidence_spans=[cv])
        needed = ProficiencySkill(skill_id=jd_id, type="explicit", evidence_spans=["Optimize SQL queries"])
        match = MatchResult(jd_skill_id=jd_id, matched_cv_skill_id=matched.skill_id, soft_match=0.51, w_j=0.6)
        _, resolved = apply_resume_evidence(cv, {matched.skill_id: matched}, {jd_id: needed}, [match])
        self.assertEqual(resolved[0].matched_cv_skill_id, "none")

    def test_education_accepts_equivalent_major_across_languages(self):
        condition = Education(type="education", priority="required", quote="Sinh viên ngành Công nghệ thông tin",
                              status="enrolled", degree="Công nghệ thông tin")
        record = Study(type="education", condition_id="C1", quote="Information Technology student",
                       status="enrolled", degree="Information Technology")
        self.assertEqual(education(condition, [record])[0], "met")
