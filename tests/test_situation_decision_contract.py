from __future__ import annotations

import unittest


class SituationDecisionContractTests(unittest.TestCase):
    def test_build_decision_from_candidate(self) -> None:
        from backend.copilot.situation_policy import (
            ProviderMode,
            ResponseMode,
            SituationCandidate,
            build_decision_from_candidate,
        )

        candidate = SituationCandidate(
            situation_id="social.praise",
            confidence=0.93,
            priority=40,
            matched=True,
            reason="praise phrase",
            signals=("praise",),
            metadata={"raw_message": "good job"},
        )

        decision = build_decision_from_candidate(candidate)

        self.assertEqual(decision.situation_id, "social.praise")
        self.assertEqual(decision.family, "social")
        self.assertEqual(decision.response_mode, ResponseMode.FAST_VERBALIZER)
        self.assertIn(decision.provider_mode, {ProviderMode.TINY_NO_THINK_VERBALIZER, ProviderMode.NO_PROVIDER})
        self.assertFalse(decision.selected_finding_allowed)
        self.assertFalse(decision.evidence_required)
        self.assertEqual(len(decision.candidates), 1)
        self.assertNotIn("raw_message", decision.to_audit_metadata())

    def test_decision_context_and_canonical_helpers(self) -> None:
        from backend.copilot.situation_policy import SituationCandidate, build_decision_from_candidate

        decision = build_decision_from_candidate(
            SituationCandidate(
                situation_id="dspm.count.severity_subset",
                confidence=0.97,
                priority=70,
                matched=True,
                reason="severity count",
                signals=("severity", "count"),
            )
        )

        self.assertTrue(decision.allows_context("count_scope"))
        self.assertFalse(decision.allows_context("selected_finding"))
        self.assertTrue(decision.requires_canonical_answer())
        route_metadata = decision.to_route_metadata()
        self.assertEqual(route_metadata["situation_id"], "dspm.count.severity_subset")
        self.assertTrue(route_metadata["situation_canonical_required"])

    def test_route_id_mapping(self) -> None:
        from backend.copilot.situation_policy import situation_from_route_id

        self.assertEqual(situation_from_route_id("malformed_output_complaint"), "language.malformed_output")
        self.assertEqual(situation_from_route_id("language_complaint"), "language.complaint")
        self.assertEqual(situation_from_route_id("artifact_link_or_download_help", {"repair_intent": "artifact_link"}), "artifact.full_link_request")
        self.assertEqual(situation_from_route_id("artifact_link_or_download_help", {"repair_intent": "artifact_create"}), "artifact.create_report")
        self.assertEqual(situation_from_route_id("aggregate_scope_remediation"), "workflow.aggregate_remediation")
        self.assertEqual(situation_from_route_id("scan_delta_or_what_changed"), "workflow.scan_delta")
        self.assertEqual(situation_from_route_id("fix_now_top_risks"), "workflow.fix_now_top_risks")
        self.assertEqual(situation_from_route_id("professional_followup", {"professional_intent": "manager_summary"}), "workflow.manager_summary")
        self.assertIsNone(situation_from_route_id("professional_followup", {"professional_intent": "unknown"}))

    def test_route_decision_bridge(self) -> None:
        from backend.copilot.situation_policy import decision_from_route_decision

        class FakeRouteDecision:
            route_id = "scan_delta_or_what_changed"
            answer_type = "scan_delta"
            priority = 78
            reason = "message asks what changed between scans"
            signals = ["professional_intent:scan_delta"]
            provider_allowed = False
            translator_allowed = False
            selected_finding_used = False
            count_scope_used = False
            artifact_scope_used = False
            metadata = {"professional_intent": "scan_delta", "raw_message": "what changed?"}

        decision = decision_from_route_decision(FakeRouteDecision())

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.situation_id, "workflow.scan_delta")
        self.assertEqual(decision.family, "analyst_workflow")
        self.assertFalse(decision.provider_allowed)
        self.assertTrue(decision.evidence_required)
        audit = decision.to_audit_metadata()
        self.assertEqual(audit["situation_id"], "workflow.scan_delta")
        self.assertNotIn("raw_message", audit)


if __name__ == "__main__":
    unittest.main()
