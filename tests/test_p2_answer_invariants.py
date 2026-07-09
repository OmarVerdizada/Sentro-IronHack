from __future__ import annotations

import unittest

from backend.copilot import conversation_polish


class P2AnswerInvariantTests(unittest.TestCase):
    def test_internal_language_fallback_blocked(self) -> None:
        decision = conversation_polish.validate_final_answer(
            message="ver də bəs",
            answer="Cavab dili qarışmışdı, ona görə cavabı təhlükəsiz şəkildə Azərbaycan dilində saxlayıram.",
            language="az",
            metadata={},
            session_state={"active_task_frame": {"action": "representative_detail", "scope_kind": "severity", "scope_values": ["MEDIUM"]}},
            task_type="legacy_provider_fallback",
        )

        self.assertNotIn("Cavab dili qarışmışdı", decision.answer)
        self.assertNotIn("sualı təkrar göndərin", decision.answer)
        self.assertEqual(decision.metadata.get("polish_gate_used"), True, decision.metadata)
        self.assertEqual(decision.metadata.get("polish_internal_text_blocked"), True, decision.metadata)
        self.assertEqual(decision.metadata.get("polish_language_repair_applied"), True, decision.metadata)

    def test_turkish_leakage_blocked(self) -> None:
        decision = conversation_polish.validate_final_answer(
            message="nələr edəbilirsən",
            answer="Çok iyidir, hazırım, çekinmeyin.",
            language="az",
            metadata={},
            session_state={},
            task_type="capability_help",
        )

        self.assertNotIn("Çok", decision.answer)
        self.assertNotIn("hazırım", decision.answer)
        self.assertNotIn("çekinmeyin", decision.answer)
        self.assertIn("Çox", decision.answer)
        self.assertEqual(decision.metadata.get("polish_turkish_leakage_blocked"), True, decision.metadata)

    def test_forced_scope_violation_repaired_to_precise_clarification(self) -> None:
        decision = conversation_polish.validate_final_answer(
            message="biri haqqında dedim",
            answer="CRITICAL scope üzrə bir tapıntını açıram: ma_secret_boardpackets_000.docx - CRITICAL",
            language="az",
            metadata={"selected_finding_used": True},
            session_state={"active_task_frame": {"action": "representative_detail", "scope_kind": "severity", "scope_values": ["MEDIUM"], "object_alias": "alert_as_finding"}},
            task_type="critical_finding_details",
        )

        self.assertNotIn("CRITICAL", decision.answer)
        self.assertIn("MEDIUM", decision.answer)
        self.assertEqual(decision.metadata.get("polish_scope_violation"), True, decision.metadata)
        self.assertEqual(decision.metadata.get("polish_repair_action"), "clarify", decision.metadata)
        self.assertEqual(decision.metadata.get("selected_finding_suppressed"), True, decision.metadata)


if __name__ == "__main__":
    unittest.main()
