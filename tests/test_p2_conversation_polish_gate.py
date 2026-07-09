from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, setup_tenant


FORBIDDEN = (
    "Cavab dili qarışmışdı",
    "Cavabda dil qarışığı aşkarlandı",
    "sualı təkrar göndərin",
    "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm",
    "Say, siyahı və ya müqayisə sualını yazın",
    "Çok",
    "hazırım",
    "çekinmeyin",
    "Göstərilən 10 nəticə",
)


class P2ConversationPolishGateTests(unittest.TestCase):
    def test_scope_violation_blocked_after_task_frame_repair(self) -> None:
        principal, conv_id = setup_tenant("p2-scope")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        response = chat(principal, conv_id, "biri haqqında dedim", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        self.assertEqual(response.metadata.get("polish_gate_used"), True, response.metadata)
        self.assertEqual(response.metadata.get("polish_scope_violation"), False, response.metadata)
        self.assertEqual(response.metadata.get("polish_passed"), True, response.metadata)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_operation_boundary_blocks_finding_list(self) -> None:
        principal, conv_id = setup_tenant("p2-scan-boundary")

        response = chat(principal, conv_id, "File server scan səhifəsindən skan edəbilmirsən?", language="az")
        audit = latest_audit(principal)

        self.assertIn("chat içindən yeni scan başlatmaq dəstəklənmir", response.answer)
        self.assertNotIn("1.", response.answer)
        self.assertNotIn("CRITICAL - risk balı", response.answer)
        self.assertEqual(response.metadata.get("polish_operation_boundary_checked"), True, response.metadata)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_generic_fallback_blocked_for_meta_complaint(self) -> None:
        principal, conv_id = setup_tenant("p2-meta")

        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        response = chat(principal, conv_id, "niyə sən söhbəti track etmirsən?", language="az")
        audit = latest_audit(principal)

        self.assertNotIn("Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm", response.answer)
        self.assertIn("söhbət kontekstini", response.answer)
        self.assertEqual(response.metadata.get("polish_fallback_family_checked"), True, response.metadata)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_frustration_correction_tone(self) -> None:
        principal, conv_id = setup_tenant("p2-frustration")

        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        chat(principal, conv_id, "biri haqqında dedim", language="az")
        response = chat(principal, conv_id, "bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??", language="az")
        audit = latest_audit(principal)

        self.assertIn("Haqlısınız", response.answer)
        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        self.assertNotIn("🙂", response.answer)
        self.assertEqual(response.metadata.get("polish_user_frustration_detected"), True, response.metadata)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_response_length_and_metric_gate(self) -> None:
        principal, conv_id = setup_tenant("p2-length-metric")

        greeting = chat(principal, conv_id, "salam", language="az")
        count = chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")

        self.assertLessEqual(len([s for s in greeting.answer.replace("!", ".").split(".") if s.strip()]), 2)
        self.assertEqual(greeting.metadata.get("polish_response_length_policy_applied"), True, greeting.metadata)
        self.assertIn("Metrik: file_level_finding_count", count.answer)
        self.assertIn("alert", count.answer.lower())
        self.assertEqual(count.metadata.get("polish_gate_used"), True, count.metadata)


if __name__ == "__main__":
    unittest.main()
