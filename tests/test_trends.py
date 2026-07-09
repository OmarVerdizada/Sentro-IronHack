from __future__ import annotations

import unittest
import os
import tempfile

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-trends-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")


class TrendAnalysisTests(unittest.TestCase):
    def test_single_scan_has_unknown_direction(self):
        from backend.copilot.trends import compute_trend_analysis

        result = compute_trend_analysis(
            [
                {
                    "scan_id": "scan-1",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "findings_by_severity": {"critical": 1, "high": 0, "medium": 0, "low": 0},
                    "total_assets": 10,
                    "exposed_assets": 1,
                    "remediated_count": 0,
                    "total_actionable": 1,
                }
            ]
        )

        self.assertEqual(result.direction, "unknown")
        self.assertIn("trend", result.summary_en.lower())

    def test_improving_trend_detected(self):
        from backend.copilot.trends import compute_trend_analysis

        result = compute_trend_analysis(
            [
                {
                    "scan_id": "scan-1",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "findings_by_severity": {"critical": 5, "high": 4, "medium": 0, "low": 0},
                    "total_assets": 10,
                    "exposed_assets": 5,
                    "remediated_count": 0,
                    "total_actionable": 9,
                },
                {
                    "scan_id": "scan-2",
                    "timestamp": "2026-01-02T00:00:00Z",
                    "findings_by_severity": {"critical": 1, "high": 1, "medium": 0, "low": 0},
                    "total_assets": 10,
                    "exposed_assets": 1,
                    "remediated_count": 3,
                    "total_actionable": 2,
                },
            ]
        )

        self.assertEqual(result.direction, "improving")
        self.assertLess(result.critical_delta, 0)

    def test_degrading_trend_detected(self):
        from backend.copilot.trends import compute_trend_analysis

        result = compute_trend_analysis(
            [
                {
                    "scan_id": "scan-1",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "findings_by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 1},
                    "total_assets": 10,
                    "exposed_assets": 0,
                    "remediated_count": 1,
                    "total_actionable": 1,
                },
                {
                    "scan_id": "scan-2",
                    "timestamp": "2026-01-02T00:00:00Z",
                    "findings_by_severity": {"critical": 3, "high": 2, "medium": 0, "low": 0},
                    "total_assets": 10,
                    "exposed_assets": 3,
                    "remediated_count": 0,
                    "total_actionable": 5,
                },
            ]
        )

        self.assertEqual(result.direction, "worsening")
        self.assertGreater(result.critical_delta, 0)

    def test_trend_renderer_outputs_en_and_az(self):
        from backend.copilot.skill_renderers import render_trend_analysis
        from backend.copilot.trends import compute_trend_analysis

        result = compute_trend_analysis(
            [
                {
                    "scan_id": "scan-1",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "findings_by_severity": {"critical": 1, "high": 1},
                    "total_assets": 10,
                    "exposed_assets": 1,
                    "remediated_count": 0,
                    "total_actionable": 2,
                },
                {
                    "scan_id": "scan-2",
                    "timestamp": "2026-01-02T00:00:00Z",
                    "findings_by_severity": {"critical": 0, "high": 1},
                    "total_assets": 10,
                    "exposed_assets": 1,
                    "remediated_count": 1,
                    "total_actionable": 1,
                },
            ]
        )
        payload = result.to_dict()

        en = render_trend_analysis(payload, "en")
        az = render_trend_analysis(payload, "az")

        self.assertIn("Trend analysis", en)
        self.assertIn("Trend analizi", az)
        self.assertNotIn("found in scan", az)
        self.assertNotIn("aşkar olunub", en)

    def test_planner_routes_trend_analysis(self):
        from backend.copilot.language import analyze_message
        from backend.copilot.planner import heuristic_plan

        message = "Show scan trend over time"
        plan = heuristic_plan(message, analyze_message(message), {})

        self.assertEqual(plan.task_type, "trend_analysis")
        self.assertFalse(plan.requires_llm_final_answer)


if __name__ == "__main__":
    unittest.main()
