from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, setup_tenant


class P0ScanActionBoundaryTests(unittest.TestCase):
    def test_scan_start_unsupported_boundary(self) -> None:
        principal, conv_id = setup_tenant("p0-scan-start")
        response = chat(principal, conv_id, "yeni bir skan et", language="az")
        audit = latest_audit(principal)

        self.assertIn("chat içindən yeni scan başlatmaq dəstəklənmir", response.answer)
        self.assertNotIn("Cavabda dil qarışığı aşkarlandı", response.answer)
        self.assertNotIn("Göstərilən 10 nəticə", response.answer)
        self.assertEqual(audit.get("operation_intent"), "scan_start", audit)
        self.assertEqual(audit.get("operation_supported"), False, audit)
        self.assertEqual(audit.get("unsupported_action_answered"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_scan_capability_question_does_not_list_findings(self) -> None:
        principal, conv_id = setup_tenant("p0-scan-capability")
        response = chat(principal, conv_id, "Fiel server scan səhifəsindən skan edəbilmirsən?", language="az")
        audit = latest_audit(principal)

        self.assertIn("File Server Scan", response.answer)
        self.assertIn("chat içindən yeni scan başlatmaq dəstəklənmir", response.answer)
        self.assertNotIn("Göstərilən 10 nəticə", response.answer)
        self.assertEqual(audit.get("situation_id"), "scan_action_capability_question", audit)
        self.assertEqual(audit.get("operation_intent"), "scan_capability", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_incomplete_scan_action_clarifies(self) -> None:
        principal, conv_id = setup_tenant("p0-incomplete-scan")
        response = chat(principal, conv_id, "yeni bir skan verə", language="az")
        audit = latest_audit(principal)

        self.assertIn("Yeni scan başlatmaq istəyirsiniz", response.answer)
        self.assertIn("son scan nəticəsini göstərim", response.answer)
        self.assertEqual(audit.get("situation_id"), "incomplete_scan_action_request", audit)
        self.assertEqual(audit.get("fallback_family"), "ambiguous_action_clarification", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)


if __name__ == "__main__":
    unittest.main()
