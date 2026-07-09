from __future__ import annotations

import unittest


class RouteDispatcherSituationBridgeTests(unittest.TestCase):
    def test_decision_metadata_includes_additive_situation_fields(self) -> None:
        from backend.copilot import route_dispatcher

        decision = route_dispatcher.RouteDecision(
            route_id="fix_now_top_risks",
            answer_type="fix_now_top_risks",
            priority=76,
            reason="message asks which whole-scan risks to fix first",
            signals=["professional_intent:fix_now_top_risks"],
            handler_name="professional_followup",
            provider_allowed=False,
            translator_allowed=False,
            selected_finding_used=False,
            count_scope_used=False,
            artifact_scope_used=False,
            canonical_answer_expected=True,
            metadata={"professional_intent": "fix_now_top_risks"},
        )

        metadata = route_dispatcher.decision_metadata(decision)

        self.assertEqual(metadata["route_id"], "fix_now_top_risks")
        self.assertEqual(metadata["situation_id"], "workflow.fix_now_top_risks")
        self.assertEqual(metadata["situation_family"], "analyst_workflow")
        self.assertEqual(metadata["situation_response_mode"], "DETERMINISTIC_RENDERER")
        self.assertEqual(metadata["situation_provider_mode"], "NO_PROVIDER")
        self.assertTrue(metadata["situation_evidence_required"])
        self.assertTrue(metadata["situation_canonical_required"])


if __name__ == "__main__":
    unittest.main()
