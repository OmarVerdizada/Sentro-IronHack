from __future__ import annotations

import json
import unittest

from tests._canonical_answer_harness import chat, latest_audit, session_payload, setup_tenant


class CanonicalAnswerContractTests(unittest.TestCase):
    def test_count_answer_has_canonical_file_level_metric(self):
        p, conv_id = setup_tenant("count")
        response = chat(p, conv_id, "hal hazırda sistemdə neçə ədəd tapıntı var", language="az")

        self.assertIn(response.task_type, {"count_findings", "severity_count"})
        payload = session_payload(p, conv_id)
        self.assertIn(payload.get("answer_type"), {"finding_count", "severity_count"})
        self.assertEqual(payload.get("metric", {}).get("name"), "file_level_finding_count")
        self.assertEqual(payload.get("scan_id"), "canonical-answer-scan-20260703")
        self.assertTrue(payload.get("evidence"))
        self.assertIn("Metrik: file_level_finding_count", response.answer or "")

        audit = latest_audit(p)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_final_called"), audit)

    def test_finding_list_includes_shown_total_and_metric(self):
        p, conv_id = setup_tenant("list")
        response = chat(p, conv_id, "show 3 critical findings", language="en")

        self.assertEqual(response.task_type, "critical_findings_list")
        payload = session_payload(p, conv_id)
        self.assertEqual(payload.get("answer_type"), "finding_list")
        self.assertEqual(payload.get("metric", {}).get("name"), "file_level_finding_count")
        self.assertEqual(payload.get("scan_id"), "canonical-answer-scan-20260703")
        self.assertEqual(len(payload.get("items") or []), 3)
        self.assertTrue(all(item.get("severity") == "CRITICAL" for item in payload.get("items") or []))
        self.assertEqual(payload.get("counts", {}).get("shown_count"), 3)
        self.assertEqual(payload.get("counts", {}).get("total_matching_count"), 4)
        self.assertIn("metric=file_level_finding_count", response.answer or "")

    def test_session_payload_is_safe_and_canonical(self):
        p, conv_id = setup_tenant("safe")
        chat(p, conv_id, "show 3 critical findings", language="en")

        payload = session_payload(p, conv_id)
        dumped = json.dumps(payload, ensure_ascii=False)
        for key in ("answer_type", "scan_id", "metric", "items", "counts", "evidence", "language"):
            self.assertIn(key, payload)
        self.assertNotIn("sk_live_1234567890", dumped)
        self.assertNotIn("raw secret value", dumped)


if __name__ == "__main__":
    unittest.main()
