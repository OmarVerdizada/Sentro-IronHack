from __future__ import annotations

import unittest
import os
import tempfile

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-posture-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from backend.copilot.language import analyze_message
from backend.copilot.planner import heuristic_plan


class PostureScoreTests(unittest.TestCase):
    def test_clean_scan_scores_high(self):
        from backend.copilot.posture import compute_posture_score

        result = compute_posture_score(
            findings_by_severity={"critical": 0, "high": 0, "medium": 1, "low": 2},
            total_assets=100,
            exposed_assets=1,
            remediated_count=5,
            total_actionable=5,
            previous_score=90,
        )

        self.assertGreaterEqual(result.total_score, 90)
        self.assertEqual(result.grade, "A")

    def test_critical_exposure_scores_low(self):
        from backend.copilot.posture import compute_posture_score

        result = compute_posture_score(
            findings_by_severity={"critical": 10, "high": 8, "medium": 2, "low": 0},
            total_assets=20,
            exposed_assets=12,
            remediated_count=0,
            total_actionable=20,
            previous_score=80,
        )

        self.assertLess(result.total_score, 50)
        self.assertIn(result.grade, {"D", "F"})
        self.assertEqual(result.trend_direction, "worse")

    def test_azerbaijani_summary_is_valid_az(self):
        from backend.copilot.posture import compute_posture_score

        result = compute_posture_score(
            findings_by_severity={"critical": 2, "high": 3, "medium": 0, "low": 0},
            total_assets=10,
            exposed_assets=4,
            remediated_count=1,
            total_actionable=5,
            previous_score=None,
        )

        self.assertIn("kritik tapıntı", result.summary_az)
        self.assertNotIn("aşkar olunub", result.summary_en)

    def test_perfect_breakdown_sums_to_100(self):
        from backend.copilot.posture import compute_posture_score

        result = compute_posture_score(
            findings_by_severity={},
            total_assets=10,
            exposed_assets=0,
            remediated_count=0,
            total_actionable=0,
            previous_score=None,
        )

        self.assertEqual(result.breakdown.finding_score, 40)
        self.assertEqual(result.breakdown.remediation_score, 25)
        self.assertEqual(result.breakdown.exposure_score, 20)
        self.assertEqual(result.breakdown.trend_score, 15)
        self.assertEqual(result.total_score, 100)

    def test_planner_routes_posture_score(self):
        message = "What is my DSPM posture score?"
        plan = heuristic_plan(message, analyze_message(message), {})

        self.assertEqual(plan.task_type, "posture_score")
        self.assertFalse(plan.requires_llm_final_answer)
        self.assertTrue(plan.requires_evidence)


if __name__ == "__main__":
    unittest.main()
