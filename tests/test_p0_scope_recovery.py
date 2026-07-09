from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, run, setup_tenant
from backend.copilot.session_context import load_session_context


class P0ScopeRecoveryTests(unittest.TestCase):
    def test_low_count_scope_detail_followup_suppresses_stale_selected_finding(self) -> None:
        principal, conv_id = setup_tenant("p0-low-scope")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        first = chat(principal, conv_id, "neçə ədəd low tapıntı var", language="az")
        ctx = run(load_session_context(principal, conv_id))
        self.assertEqual(ctx.get("last_count_scope_severities"), ["LOW"])
        self.assertIn("LOW", first.answer)

        second = chat(principal, conv_id, "haqqında məlumat ver", language="az")
        audit = latest_audit(principal)

        self.assertIn("LOW", second.answer)
        self.assertNotIn("CRITICAL", second.answer)
        self.assertNotIn("critical_", second.answer.lower())
        self.assertEqual(audit.get("scope_resolution_used"), True, audit)
        self.assertEqual(audit.get("scope_source"), "last_count_scope", audit)
        self.assertEqual(audit.get("selected_finding_suppressed"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_wrong_low_recovery_returns_corrected_scoped_answer(self) -> None:
        principal, conv_id = setup_tenant("p0-low-recovery")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "neçə ədəd low tapıntı var", language="az")
        chat(principal, conv_id, "haqqında məlumat ver", language="az")
        recovered = chat(principal, conv_id, "low tapıntı haqqında məlumat verməliydin e sən bu nədi verdin", language="az")
        audit = latest_audit(principal)

        self.assertIn("LOW", recovered.answer)
        self.assertIn("Haqlısınız", recovered.answer)
        self.assertNotIn("CRITICAL", recovered.answer)
        self.assertEqual(audit.get("recovery_controller_used"), True, audit)
        self.assertIn(audit.get("recovery_type"), {"wrong_scope", "selected_hijack"}, audit)
        self.assertEqual(audit.get("corrected_scope_used"), True, audit)
        self.assertEqual(audit.get("corrected_answer_returned"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_conversation_tracking_complaint_gets_meta_explanation(self) -> None:
        principal, conv_id = setup_tenant("p0-tracking")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "neçə ədəd low tapıntı var", language="az")
        chat(principal, conv_id, "haqqında məlumat ver", language="az")
        response = chat(principal, conv_id, "niyə sən söhbəti track etmirsən?", language="az")
        audit = latest_audit(principal)

        self.assertIn("söhbət", response.answer.lower())
        self.assertIn("LOW", response.answer)
        self.assertNotIn("Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm", response.answer)
        self.assertEqual(audit.get("fallback_family"), "meta_tracking_explanation", audit)
        self.assertEqual(audit.get("recovery_controller_used"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)


if __name__ == "__main__":
    unittest.main()
