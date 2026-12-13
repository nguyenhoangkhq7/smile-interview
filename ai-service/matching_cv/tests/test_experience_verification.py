"""Regression tests for source-linked durations. No live API calls or actual CVs."""
import unittest
from unittest.mock import AsyncMock, patch

from matching_cv.app.eligibility import service
from matching_cv.app.eligibility.models import Experience, Observations, Period, Requirements
from matching_cv.app.eligibility.rules import experience
from matching_cv.app.eligibility.work_history import grounded_role

UNKNOWN = "insufficient_evidence"


def requirement(domain="Python and SQL", months=24, **fields):
    return Experience(type="experience", quote=f"{months} months {domain}", priority="required",
                      operator=">=", months=months, domain=domain, **fields)


def role(quote, **fields):
    return Period(condition_id="C1", type="experience", relevance="confirmed", scope="role",
                  quote=quote, **fields)


def total(quote, months):
    return role(quote, months=months).model_copy(update={"scope": "explicit_domain_total"})


def dated(quote, month="2026-12"):
    return grounded_role(role(quote), quote, month)


class ScopeTest(unittest.TestCase):
    def test_missing_domain_can_use_verbatim_grouped_technologies(self):
        condition = requirement("Node.js (Express or NestJS) and React", months=36,
                                technology_groups=[["Node.js"], ["Express", "NestJS"], ["React"]])
        condition = condition.model_copy(update={"domain": None})
        valid = dated("Jun 2022 – Present: shipped NestJS + React")
        self.assertEqual(experience(condition, [valid])[0], "met")
        self.assertEqual(experience(condition, [dated("Jun 2022 – Present: NestJS only")])[0], UNKNOWN)
        no_scope = condition.model_copy(update={"quote": "36 months", "technology_groups": [["Python"]]})
        self.assertEqual(experience(no_scope, [valid])[0], UNKNOWN)

    def test_production_context_and_both_tools_must_refer_to_the_same_period(self):
        jd = requirement("Java and Spring Boot in production", technology_groups=[["Java", "Spring Boot"]])
        jd = jd.model_copy(update={"domain": None})
        summary = total("4 years building Java/Spring Boot microservices.", 48)
        partial = dated("Jan 2023 – Present: Spring Boot in production")
        self.assertEqual(experience(jd, [summary, partial])[0], UNKNOWN)
        wrong = total("4 years building Java/Spring Boot services. Production support on PHP.", 48)
        self.assertEqual(experience(jd, [wrong])[0], UNKNOWN)
        adequate = dated("Jan 2023 – Present: Java and Spring Boot in production")
        self.assertEqual(experience(jd, [summary, adequate])[0], "met")
        self.assertEqual(experience(jd, [total("3 years Java and Spring Boot in production", 36)])[0], "met")

    def test_duration_does_not_spill_into_a_separate_claim(self):
        for quote in (
            "3.5 years building data pipelines. Strong Python and SQL foundation.",
            "3.5 years building pipelines; Python and SQL",
            "3.5 years using Python\nSkills: SQL",
            "3.5 years using Python without SQL",
            "3.5 years using Python and PostgreSQL",
            "3.5 years in data engineering. Built pipelines in Python and SQL.",
        ):
            with self.subTest(quote=quote):
                self.assertEqual(experience(requirement(), [total(quote, 42)])[0], UNKNOWN)

    def test_technology_compound_and_named_alternatives(self):
        jd = requirement("Node.js (Express or NestJS) and React")
        for stack, expected in [("NestJS + React", "met"), ("Node.js/Express and React", "met"),
                                ("Express only", UNKNOWN), ("Node.js + React", UNKNOWN)]:
            self.assertEqual(experience(jd, [total("2 years using " + stack, 24)])[0], expected)
        optional = requirement("Java or Python")
        self.assertEqual(experience(optional, [total("2 years of Python", 24)])[0], "met")

    def test_unknown_technologies_come_from_jd_groups_not_a_fixed_list(self):
        jd = requirement("Dart and Flutter", technology_groups=[["Dart"], ["Flutter"]])
        self.assertEqual(experience(jd, [total("3 years Dart. Learning Flutter", 36)])[0], UNKNOWN)
        self.assertEqual(experience(jd, [total("3 years Dart and Flutter", 36)])[0], "met")

    def test_cannot_add_separate_single_technology_roles(self):
        items = [dated("Jan 2020 - Dec 2021 Python"), dated("2022-01 - 2023-12 SQL")]
        self.assertEqual(experience(requirement(), items)[0], UNKNOWN)
        combined = dated("2022-01 - 2023-12 Python and SQL")
        self.assertEqual(experience(requirement(), items + [combined])[0], "met")

    def test_explicit_short_total_is_a_failure_but_short_work_history_is_not(self):
        jd = requirement()
        self.assertEqual(experience(jd, [total("18 months with Python and SQL", 18)])[0], "not_met")
        self.assertEqual(experience(jd, [dated("Jan 2023 – Jun 2024 Python & SQL")])[0], UNKNOWN)
        self.assertEqual(experience(jd, [total("18+ months Python and SQL", 18)])[0], UNKNOWN)

    def test_sufficient_summary_and_longer_history_do_not_double_count(self):
        summary = total("2 years with Python and SQL", 24)
        history = dated("01/2024 - Present: built pipelines in Python and SQL")
        status, reason = experience(requirement(), [summary, history])
        self.assertEqual(status, "met")
        self.assertIn("24 tháng", reason)
        self.assertIn("36 tháng", reason)
        self.assertNotIn("60 tháng", reason)
        self.assertEqual(experience(requirement(months=30), [summary, history])[0], UNKNOWN)

    def test_unscoped_summary_is_not_a_veto_of_sufficient_dated_work(self):
        broad = total("4 years engineering. Python and SQL.", 48)
        job = dated("Feb 2023 – Present: built pipelines with Python and SQL")
        self.assertEqual(experience(requirement(), [broad, job])[0], "met")

    def test_upper_bound_and_exact_thresholds(self):
        job = dated("Jan 2024 – Present: Python and SQL")
        for op in ("<", "<=", "="):
            jd = requirement().model_copy(update={"operator": op})
            self.assertEqual(experience(jd, [job])[0], "not_met")


class HistoryTest(unittest.TestCase):
    def test_present_uses_only_explicit_markers_and_inclusive_months(self):
        for interval in ("Jan 2025 – Present", "January 2025 to Current", "2025-01 — ongoing",
                         "01/2025 - Hiện tại", "Tháng 1/2025 – Đến nay", "01.2025 đến nay"):
            with self.subTest(interval=interval):
                text = interval + " Python and SQL"
                self.assertEqual(experience(requirement(), [dated(text, "2026-11")])[0], UNKNOWN)
                status, reason = experience(requirement(), [dated(text)])
                self.assertEqual(status, "met")
                self.assertIn("24 tháng", reason)
                self.assertIn("12/2026", reason)

    def test_unverified_dates_and_future_jobs_cannot_pass(self):
        for text in ("Python and SQL", "Jan 2020 - Python and SQL", "Jan 2020 - Dec 2030 Python and SQL",
                     "Jan 2020 - Dec 2019 Python and SQL", "Jan 2027 – Present Python and SQL",
                     "Jan 2020 – Dec 2022 Python. Jan 2023 – Present SQL"):
            record = role(text, start="2020-01", end="2026-06")
            self.assertEqual(experience(requirement(), [grounded_role(record, text, "2026-12")])[0], UNKNOWN)

    def test_overlaps_with_current_job_count_once(self):
        roles = [dated("01/2025 - 12/2025 Python SQL"), dated("06/2025 - hiện tại Python SQL")]
        self.assertEqual(experience(requirement(months=25), roles)[0], UNKNOWN)
        self.assertEqual(experience(requirement(), roles)[0], "met")

    def test_missing_date_in_bullet_needs_unique_matching_header(self):
        quote = "Built Python and SQL pipelines."
        bullet = role(quote, start="2023-05")
        for prefix, expected in [("May 2023 – Present\n", "met"), ("May 2022 – Present\n", UNKNOWN),
                                 ("May 2023 – Present\nSKILLS\n", UNKNOWN), ("", UNKNOWN)]:
            resolved = grounded_role(bullet, prefix + quote, "2026-12")
            self.assertEqual(experience(requirement(), [resolved])[0], expected)


class PipelineTest(unittest.IsolatedAsyncioTestCase):
    async def test_report_without_summary_and_month_rollover(self):
        jd = requirement()
        quote = "Python & SQL engineer Jan 2025 - Present"
        observed = Observations(records=[role(quote, start="2025-01")])
        with patch.object(service, "analysis_month", return_value="2026-12"):
            report = await service.check_eligibility(quote, jd.quote, AsyncMock(
                side_effect=[Requirements(conditions=[jd]), observed]))
        self.assertEqual(report.results[0].status, "met")
        self.assertEqual(report.results[0].cv_quotes, [quote])

    async def test_extractor_confirmation_does_not_override_source(self):
        jd = requirement()
        quote = "3.5 years in analytics. Strong Python and SQL foundation."
        data = Observations(records=[total(quote, 42)])
        report = await service.check_eligibility(quote, jd.quote, AsyncMock(
            side_effect=[Requirements(conditions=[jd]), data]))
        self.assertEqual(report.results[0].status, UNKNOWN)
        self.assertIn("Python and SQL", report.results[0].reason)
