import unittest

from app.study_drill_content import GuidedData, log_exercise, metric_exercise


class StudyDrillContentTest(unittest.TestCase):
    def test_log_answers_come_from_rendered_lines(self):
        material, questions = log_exercise(dict(steps=["extract", "validate", "load"], failed_index=1, error="missing id"))
        self.assertIn("L2 | validate | FAILED · missing id", material)
        self.assertIn("L3 | load | SKIPPED", material)
        self.assertEqual([q["choices"][q["correct"]] for q in questions], ["validate", "L2"])
        self.assertTrue(all(q["explanation"] in material for q in questions))

    def test_log_rejects_ambiguous_and_misleading_evidence(self):
        for steps, index in [(["A", "a", "b"], 0), (["a", "b", "c"], 2), (["a", "b\nL2", "c"], 1)]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                log_exercise(dict(steps=steps, failed_index=index, error="timeout"))

    def test_metrics_grade_best_eligible_row(self):
        rows = [dict(name=n, quality=q, latency=t) for n, q, t in [("A", 95, 101), ("B", 90, 100), ("C", 75, 20)]]
        _, (question,) = metric_exercise(dict(rows=rows, limit_ms=100))
        self.assertEqual(question["choices"][question["correct"]], "B")
        rows[2]["quality"] = 90
        with self.assertRaises(ValueError):
            metric_exercise(dict(rows=rows, limit_ms=100))

    def test_unsupported_skill_requires_guidance_and_checklist(self):
        with self.assertRaises(ValueError):
            GuidedData.model_validate(dict(scenario="test", instructions="practice", checklist=[]))
