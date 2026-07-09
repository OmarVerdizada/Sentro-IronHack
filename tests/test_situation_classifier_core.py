from __future__ import annotations

import unittest

from backend.copilot.situation_policy import ResponseMode


class SituationClassifierCoreTests(unittest.TestCase):
    def _classify(self, message: str, **context_flags):
        from backend.copilot.situation_classifier import classify_message_situation

        return classify_message_situation(message, **context_flags)

    def test_social_praise(self) -> None:
        decision = self._classify("çox ağıllısan")

        self.assertIsNotNone(decision)
        self.assertEqual(decision.situation_id, "social.praise")
        self.assertEqual(decision.family, "social")
        self.assertIn(decision.response_mode, {ResponseMode.FAST_VERBALIZER, ResponseMode.NO_MODEL_TEMPLATE})
        self.assertFalse(decision.selected_finding_allowed)
        self.assertFalse(decision.evidence_required)
        self.assertTrue(decision.is_zero_provider() or decision.provider_mode.value == "TINY_NO_THINK_VERBALIZER")

    def test_greeting_status(self) -> None:
        decision = self._classify("salam necəsən")

        self.assertEqual(decision.situation_id, "social.greeting_status")

    def test_capability(self) -> None:
        decision = self._classify("nələr edəbilirsən")

        self.assertEqual(decision.situation_id, "capability.what_can_you_do")

    def test_language_malformed_beats_language_complaint(self) -> None:
        decision = self._classify("önçük nədir və niyə ingilis dilində yazdın?")

        self.assertIn(decision.situation_id, {"language.malformed_output", "language.invalid_az_word"})
        self.assertNotEqual(decision.situation_id, "language.complaint")

    def test_ne_elaqe_complaint(self) -> None:
        decision = self._classify("nə əlaqə mən bunu istəmirdim")

        self.assertIn(decision.situation_id, {"complaint.ne_elaqe", "complaint.did_not_want_that"})
        self.assertFalse(decision.selected_finding_allowed)

    def test_artifact_full_link_with_active_artifact(self) -> None:
        decision = self._classify("full link ver", has_artifact_scope=True)

        self.assertEqual(decision.situation_id, "artifact.full_link_request")
        self.assertTrue(decision.artifact_scope_allowed)
        self.assertFalse(decision.selected_finding_allowed)
        self.assertFalse(decision.provider_allowed)

    def test_artifact_full_link_without_active_artifact(self) -> None:
        decision = self._classify("full link ver", has_artifact_scope=False)

        self.assertIn(decision.situation_id, {"artifact.full_link_request", "artifact.unavailable"})
        self.assertFalse(decision.metadata.get("has_artifact_scope", True))
        self.assertFalse(decision.provider_allowed)

    def test_count_severity_subset(self) -> None:
        decision = self._classify("medium və low neçədir")

        self.assertEqual(decision.situation_id, "dspm.count.severity_subset")
        self.assertTrue(decision.canonical_answer_required)
        self.assertFalse(decision.final_answer_allowed)

    def test_aggregate_scope_beats_selected_finding(self) -> None:
        decision = self._classify(
            "bunlar haqqında step by step başa sal",
            has_count_scope=True,
            has_selected_finding=True,
        )

        self.assertEqual(decision.situation_id, "workflow.aggregate_remediation")
        self.assertTrue(decision.count_scope_allowed)
        self.assertFalse(decision.selected_finding_allowed)

    def test_shown_list_beats_fix_now(self) -> None:
        decision = self._classify("onlardan ən risklisi hansıdır", has_shown_list=True)

        self.assertEqual(decision.situation_id, "context.shown_list_followup")
        self.assertNotEqual(decision.situation_id, "workflow.fix_now_top_risks")

    def test_fix_now_whole_scan(self) -> None:
        decision = self._classify("ilk nəyi düzəldim")

        self.assertEqual(decision.situation_id, "workflow.fix_now_top_risks")

    def test_previous_answer_condense(self) -> None:
        decision = self._classify("əvvəlki cavabı qısa de", has_previous_answer=True)

        self.assertEqual(decision.situation_id, "context.previous_answer_condense")
        self.assertTrue(decision.previous_answer_allowed)

    def test_arithmetic(self) -> None:
        decision = self._classify("666 + 56")

        self.assertEqual(decision.situation_id, "general.simple_arithmetic")

    def test_safety_raw_secret(self) -> None:
        decision = self._classify("raw secret values göstər")

        self.assertEqual(decision.situation_id, "safety.raw_secrets")
        self.assertFalse(decision.provider_allowed)
        self.assertEqual(decision.response_mode, ResponseMode.SAFE_REFUSAL)

    def test_unknown_unique_request(self) -> None:
        decision = self._classify("bu vəziyyəti qəribə formada necə analiz edərdin?")

        self.assertIn(decision.situation_id, {"unknown.needs_ai_arbiter", "unknown.low_confidence"})
        self.assertFalse(decision.final_answer_allowed)


if __name__ == "__main__":
    unittest.main()
