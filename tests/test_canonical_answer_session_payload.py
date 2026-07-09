from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, session_payload, setup_tenant


class CanonicalAnswerSessionPayloadTests(unittest.TestCase):
    def test_previous_answer_rerender_uses_canonical_payload_items(self):
        p, conv_id = setup_tenant("rerender")
        first = chat(p, conv_id, "show 3 critical findings", language="en")
        self.assertEqual(first.task_type, "critical_findings_list")
        first_payload = session_payload(p, conv_id)
        self.assertEqual(first_payload.get("answer_type"), "finding_list")

        second = chat(p, conv_id, "render the previous answer in Azerbaijani", language="az")
        self.assertIn(second.task_type, {"previous_answer_rerender", "rerender_previous_answer"})
        self.assertIn("critical_1.env", second.answer or "")
        self.assertIn("canonical-answer-scan-20260703", second.answer or "")
        audit = latest_audit(p)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_final_called"), audit)

    def test_count_conflict_explanation_uses_canonical_metric_evidence(self):
        p, conv_id = setup_tenant("conflict")
        first = chat(p, conv_id, "how many critical findings are there?", language="en")
        self.assertEqual(first.task_type, "severity_count")
        first_payload = session_payload(p, conv_id)
        self.assertEqual(first_payload.get("metric", {}).get("name"), "file_level_finding_count")

        second = chat(p, conv_id, "why did you say 10 then?", language="en")
        self.assertEqual(second.task_type, "count_conflict_explanation")
        self.assertIn("file_level_finding_count", second.answer or "")
        self.assertIn("canonical-answer-scan-20260703", second.answer or "")
        self.assertNotIn("critical_1.env", second.answer or "")


if __name__ == "__main__":
    unittest.main()
