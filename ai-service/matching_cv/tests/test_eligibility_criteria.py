"""Offline regression cases for eligibility extraction, grouping and scoring."""
import json
import unittest
from unittest.mock import AsyncMock

from matching_cv.app.eligibility.groups import combine
from matching_cv.app.eligibility.models import (
    AcademicRecord, AcademicStatus, Certification, Credential, Experience, Language,
    LanguageScore, Observations, Period, Requirements,
)
from matching_cv.app.eligibility.rules import evaluate
from matching_cv.app.eligibility.service import check_eligibility, parse_response

UNKNOWN = "insufficient_evidence"


def language(exam, level, operator=">="):
    return Language(type="language", quote=f"{exam} {level}", priority="required",
                    exam=exam, level=level, operator=operator)


def score(exam, level, quote=None, key="C1"):
    return LanguageScore(type="language", condition_id=key, quote=quote or f"{exam} {level}",
                         exam=exam, level=level)


def group(logic, *children):
    return dict(type="group", priority="required", logic=logic, children=list(children),
                quote=f" {logic} ".join(child["quote"] for child in children))


class CriteriaTest(unittest.TestCase):
    def test_language_scales(self):
        for exam, threshold, actual, expected in [
            ("IELTS", "6.5", "6,5", "met"), ("TOEIC", "750", "745", "not_met"),
            ("JLPT", "N2", "N1", "met"), ("JLPT", "N2", "N3", "not_met"),
            ("CEFR", "B2", "C1", "met"), ("CEFR", "B2", "B1", "not_met"),
            ("IELTS", "6", "11", UNKNOWN), ("JLPT", "N2", "N0", UNKNOWN),
            ("TOEIC", "750", "1000", UNKNOWN),
        ]:
            with self.subTest(exam=exam, actual=actual):
                self.assertEqual(evaluate(language(exam, threshold), [score(exam, actual)])[0], expected)
        self.assertEqual(evaluate(language("IELTS", "7", ">"), [score("IELTS", "7")])[0], "not_met")

    def test_language_cannot_substitute_exam_or_target_or_invent_score(self):
        for records in [
            [score("IELTS", "6", "IELTS 6.5")], [score("JLPT", "N2", "JLPT N3")],
            [score("TOEIC", "900")], [score("IELTS", "7.5", "IELTS 5.5")],
            [score("IELTS", "7.5", "Mục tiêu IELTS 7.5")], [score("IELTS", "7.5", "IELTS Reading 7.5")],
            [score("IELTS", "7.5"), score("IELTS", "5.5")], [],
        ]:
            self.assertEqual(evaluate(language("IELTS", "7"), records)[0], UNKNOWN)

    def test_certificate_requires_the_requested_credential(self):
        condition = Certification(type="certification", priority="required", quote="CKA required", name="CKA")
        for quote, state, expected in [
            ("Certified Kubernetes Administrator (CKA)", "held", "met"),
            ("Preparing for CKA", "pending", UNKNOWN), ("CKAD", "held", UNKNOWN),
            ("Chưa có CKA", "absent", "not_met"), ("CKA course", "absent", UNKNOWN),
            ("Chưa có CKA", "held", UNKNOWN),
        ]:
            record = Credential(type="certification", name="CKA", quote=quote, status=state, condition_id="C1")
            self.assertEqual(evaluate(condition, [record])[0], expected)
        self.assertEqual(evaluate(condition, [])[0], UNKNOWN)

    def test_academic_status_needs_specific_evidence(self):
        required = AcademicStatus(type="academic_status", priority="required",
                                  quote="Sinh viên năm cuối", status="final_year")
        record = AcademicRecord(type="academic_status", condition_id="C1",
                                quote="Sinh viên năm cuối ngành CNTT", status="final_year")
        self.assertEqual(evaluate(required, [record])[0], "met")
        self.assertEqual(evaluate(required, [record.model_copy(update={"quote": "Sinh viên"})])[0], UNKNOWN)
        recent = required.model_copy(update={"status": "recent_graduate", "quote": "Mới tốt nghiệp"})
        self.assertEqual(evaluate(recent, [record])[0], UNKNOWN)
        self.assertEqual(evaluate(recent, [record.model_copy(update={"exclusive": True})])[0], "not_met")
        graduate = record.model_copy(update={"status": "recent_graduate", "quote": "Vừa tốt nghiệp"})
        self.assertEqual(evaluate(recent, [graduate])[0], "met")

    def test_months_are_checked_against_both_quotes(self):
        condition = Experience(type="experience", quote="Ít nhất 2 năm Java", priority="required",
                               domain="Java", months=24, operator=">=")
        record = Period(type="experience", condition_id="C1", quote="18 tháng Java", months=18,
                        scope="explicit_domain_total", relevance="confirmed")
        self.assertEqual(evaluate(condition, [record])[0], "not_met")
        self.assertEqual(evaluate(condition, [record.model_copy(update={"months": 30})])[0], UNKNOWN)
        self.assertEqual(evaluate(condition.model_copy(update={"months": 12}), [record])[0], UNKNOWN)

    def test_lower_bound_is_not_an_exact_total_and_ranges_are_not_minimums(self):
        condition = Experience(type="experience", quote="3+ years Java", priority="required",
                               domain="Java", months=36, operator=">=")
        cv = Period(type="experience", condition_id="C1", quote="2+ years Java", months=24,
                    scope="explicit_domain_total", relevance="confirmed")
        self.assertEqual(evaluate(condition, [cv])[0], UNKNOWN)
        interval = condition.model_copy(update={"quote": "2–3 years Java"})
        self.assertEqual(evaluate(interval, [cv])[0], UNKNOWN)

    def test_three_valued_truth_tables(self):
        states = ["met", "not_met", UNKNOWN]
        for i, left in enumerate(states):
            for j, right in enumerate(states):
                expected_and = [[0, 1, 2], [1, 1, 1], [2, 1, 2]][i][j]
                expected_or = [[0, 0, 0], [0, 1, 2], [0, 2, 2]][i][j]
                self.assertEqual(combine("AND", [left, right]), states[expected_and])
                self.assertEqual(combine("OR", [left, right]), states[expected_or])


class GroupExtractionTest(unittest.IsolatedAsyncioTestCase):
    async def test_devops_header_and_duplicated_bullet_only_count_once(self):
        header = "3+ years experience"
        bullet = "3+ years of experience in a DevOps, SRE, or platform engineering role."
        jd = f"Full-time | {header}\nREQUIREMENTS\n• {bullet}"
        main = Experience(type="experience", priority="required", domain="DevOps", quote=bullet,
                          operator=">=", months=36)
        generic = main.model_copy(update={"domain": "any", "quote": header})
        parsed = Requirements(conditions=[generic, main, main])
        cv = "4 years running Kubernetes-based infrastructure on AWS"
        record = Period(type="experience", condition_id="C2", quote=cv, months=48,
                        scope="explicit_domain_total", relevance="confirmed")
        extract = AsyncMock(side_effect=[parsed, Observations(records=[record])])
        report = await check_eligibility(cv, jd, extract)
        self.assertEqual([(r.jd_quote, r.status) for r in report.results], [(bullet, "met")])
        self.assertEqual(list(extract.await_args.args[1]["conditions"]), ["C2"])

    async def test_distinct_total_and_specialization_both_count(self):
        total = Experience(type="experience", priority="required", quote="5+ years experience",
                           domain="any", months=60, operator=">=")
        scoped = total.model_copy(update={"domain": "Java", "months": 24, "quote": "2+ years Java"})
        parsed = Requirements(conditions=[total, scoped])
        extract = AsyncMock(side_effect=[parsed, Observations(records=[])])
        report = await check_eligibility("CV", "5+ years experience including 2+ years Java", extract)
        self.assertEqual(len(report.results), 2)

    async def test_optional_certificate_in_devops_example_is_not_an_entry_condition(self):
        quote = "Certified Kubernetes Administrator (CKA) or AWS certification."
        jd = "NICE TO HAVE\n• " + quote
        for priority in ("preferred", "required"):
            item = Certification(type="certification", quote=quote, name="CKA", priority=priority)
            extract = AsyncMock(return_value=Requirements(conditions=[item]))
            self.assertEqual((await check_eligibility("CKA", jd, extract)).results, [])
            extract.assert_awaited_once()

    async def test_nested_expression_flat_report_and_trace(self):
        either = group("OR", language("IELTS", "6.5").model_dump(), language("TOEIC", "750").model_dump())
        required = dict(type="certification", name="CKA", priority="required", quote="CKA required")
        root = group("AND", required, either)
        records = [
            Credential(type="certification", condition_id="C1.1", quote="CKA", name="CKA", status="held"),
            score("TOEIC", "800", key="C1.2.2"),
        ]
        extract = AsyncMock(side_effect=[Requirements(conditions=[root]), Observations(records=records)])
        report = await check_eligibility("CKA, TOEIC 800", root["quote"], extract)
        self.assertEqual(report.state, "complete")
        self.assertEqual(len(report.results), 1)
        row = report.results[0]
        self.assertEqual((row.type, row.status, row.cv_quotes), ("group", "met", ["CKA", "TOEIC 800"]))
        self.assertIn("ít nhất một", row.reason)
        self.assertIn("IELTS 6.5 — Chưa đủ thông tin", row.reason)
        self.assertEqual(list(extract.await_args.args[1]["conditions"]), ["C1.1", "C1.2.1", "C1.2.2"])

    async def test_ungrounded_branch_cannot_make_or_easier_to_reject(self):
        root = group("OR", language("JLPT", "N2").model_dump(), language("TOEIC", "750").model_dump())
        root["quote"] = "JLPT N2 OR TOEIC 600"
        extract = AsyncMock(return_value=Requirements(conditions=[root]))
        report = await check_eligibility("JLPT N3", root["quote"], extract)
        self.assertEqual(report.state, "partial")
        self.assertEqual(report.results[0].status, UNKNOWN)
        extract.assert_awaited_once()

    async def test_wrong_connector_is_flagged_instead_of_weakening_an_and(self):
        root = group("AND", language("IELTS", "6.5").model_dump(), language("TOEIC", "750").model_dump())
        root["logic"] = "OR"
        extract = AsyncMock(return_value=Requirements(conditions=[root]))
        report = await check_eligibility("IELTS 7", root["quote"], extract)
        self.assertEqual(report.state, "partial")
        self.assertEqual(report.results[0].status, UNKNOWN)
        extract.assert_awaited_once()

    async def test_skills_mislabeled_as_credential_or_school_are_filtered(self):
        jd = "Solid AWS experience. Python."
        items = [Certification(type="certification", priority="required", quote="Solid AWS experience.", name="AWS"),
                 AcademicStatus(type="academic_status", priority="required", quote="Python.", status="enrolled")]
        extract = AsyncMock(return_value=Requirements(conditions=items))
        report = await check_eligibility("AWS", jd, extract)
        self.assertFalse(report.results)
        extract.assert_awaited_once()

    async def test_malformed_rows_do_not_discard_other_conditions(self):
        rule = language("IELTS", "6.5").model_dump()
        parsed = parse_response(Requirements, json.dumps({"conditions": [
            rule, {"type": "skill"}, language("TOEIC", "700").model_dump(),
        ]}))
        records = parse_response(Observations, json.dumps({"records": [
            score("IELTS", "7").model_dump(), {"type": "language", "condition_id": "C2"},
        ]}))
        extract = AsyncMock(side_effect=[parsed, records])
        report = await check_eligibility("IELTS 7", "IELTS 6.5. TOEIC 700", extract)
        self.assertEqual(report.state, "partial")
        self.assertEqual([r.status for r in report.results], ["met", UNKNOWN])

    async def test_unknown_alternative_does_not_fail_the_group(self):
        root = group("OR", language("JLPT", "N2").model_dump(), language("TOEIC", "750").model_dump())
        data = Observations(records=[score("JLPT", "N3", key="C1.1")])
        extract = AsyncMock(side_effect=[Requirements(conditions=[root]), data])
        report = await check_eligibility("JLPT N3", root["quote"], extract)
        self.assertEqual(report.results[0].status, UNKNOWN)
