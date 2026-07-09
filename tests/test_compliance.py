from __future__ import annotations

import unittest
import os
import tempfile

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-compliance-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")


class ComplianceMappingTests(unittest.TestCase):
    def test_private_key_alias_maps_to_frameworks(self):
        from backend.copilot.compliance import get_compliance_for_finding

        mappings = get_compliance_for_finding("private_key")
        frameworks = {mapping.framework for mapping in mappings}

        self.assertIn("ISO 27001", frameworks)
        self.assertIn("SOC 2", frameworks)

    def test_framework_filter(self):
        from backend.copilot.compliance import get_compliance_for_finding

        mappings = get_compliance_for_finding("pii", framework="GDPR")

        self.assertTrue(mappings)
        self.assertEqual({mapping.framework for mapping in mappings}, {"GDPR"})

    def test_unknown_finding_type_returns_empty(self):
        from backend.copilot.compliance import get_compliance_for_finding

        self.assertEqual(get_compliance_for_finding("not_a_known_type"), [])

    def test_summary_aggregates_counts(self):
        from backend.copilot.compliance import get_compliance_summary

        summary = get_compliance_summary(
            [
                {"type": "private_key"},
                {"type": "jwt"},
                {"type": "pii"},
                {"type": "public_exposure"},
            ]
        )

        self.assertGreaterEqual(summary["frameworks"]["ISO 27001"]["finding_count"], 2)
        self.assertGreaterEqual(summary["frameworks"]["GDPR"]["finding_count"], 1)
        self.assertGreaterEqual(summary["frameworks"]["SOC 2"]["finding_count"], 2)

    def test_compliance_renderer_outputs_en_and_az(self):
        from backend.copilot.compliance import get_compliance_summary
        from backend.copilot.skill_renderers import render_compliance_report

        payload = {
            "scan_id": "scan-1",
            "framework": None,
            "summary": get_compliance_summary([{"type": "private_key"}, {"type": "pii"}]),
        }

        en = render_compliance_report(payload, "en")
        az = render_compliance_report(payload, "az")

        self.assertIn("Compliance mapping", en)
        self.assertIn("Uyğunluq xəritəsi", az)
        self.assertNotIn("Based on the provided", az)
        self.assertNotIn("aşkar olunub", en)

    def test_planner_routes_overall_compliance_report(self):
        from backend.copilot.language import analyze_message
        from backend.copilot.planner import heuristic_plan

        message = "Show compliance report for GDPR"
        plan = heuristic_plan(message, analyze_message(message), {})

        self.assertEqual(plan.task_type, "compliance_report")
        self.assertFalse(plan.requires_llm_final_answer)


if __name__ == "__main__":
    unittest.main()
