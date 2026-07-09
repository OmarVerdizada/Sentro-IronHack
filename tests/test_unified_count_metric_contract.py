from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, session_payload, setup_tenant


class UnifiedCountMetricContractTests(unittest.TestCase):
    def test_severity_subset_distribution_uses_file_level_metric(self):
        p, conv_id = setup_tenant("subset")
        response = chat(p, conv_id, "neçə ədəd medium və low tapıntı var", language="az")

        self.assertEqual(response.task_type, "severity_subset_count")
        payload = session_payload(p, conv_id)
        self.assertEqual(payload.get("answer_type"), "severity_distribution")
        self.assertEqual(payload.get("metric", {}).get("name"), "severity_distribution_file_level")
        self.assertEqual(payload.get("scan_id"), "canonical-answer-scan-20260703")
        self.assertEqual(payload.get("counts"), {"MEDIUM": 3, "LOW": 2})
        self.assertNotIn("CRITICAL", payload.get("counts") or {})
        self.assertNotIn("HIGH", payload.get("counts") or {})
        self.assertTrue(payload.get("evidence"))
        self.assertIn("Metrik: severity_distribution_file_level", response.answer or "")
        self.assertEqual(latest_audit(p).get("provider_call_count"), 0)

    def test_risk_type_breakdown_metric_is_explicit(self):
        p, conv_id = setup_tenant("risk-type")
        response = chat(p, conv_id, "bu 72 kritikdən neçə dənəsi secret-dir?", language="az")

        self.assertEqual(response.task_type, "risk_type_breakdown")
        payload = session_payload(p, conv_id)
        self.assertEqual(payload.get("answer_type"), "risk_type_breakdown")
        self.assertEqual(payload.get("metric", {}).get("name"), "risk_type_file_count")
        self.assertEqual(payload.get("metric", {}).get("object_type"), "file")
        self.assertEqual(payload.get("scan_id"), "canonical-answer-scan-20260703")
        self.assertTrue(payload.get("evidence"))
        self.assertIn("Metrik: risk_type_file_count", response.answer or "")


if __name__ == "__main__":
    unittest.main()
