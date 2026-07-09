from __future__ import annotations

import unittest

from backend.store import read_audit_log
from tests.golden.harness import GoldenTurn, run_golden_transcript, setup_golden_tenant


class SituationClassifierDispatcherIntegrationTests(unittest.TestCase):
    def test_route_dispatcher_adds_situation_metadata(self) -> None:
        from backend.copilot import route_dispatcher

        ctx = route_dispatcher.RouteDispatchContext(message="what changed?", target_language="en")
        decision = route_dispatcher.dispatch(ctx)
        metadata = route_dispatcher.decision_metadata(decision)

        self.assertEqual(metadata["route_id"], "scan_delta_or_what_changed")
        self.assertEqual(metadata["situation_id"], "workflow.scan_delta")
        self.assertEqual(metadata["situation_family"], "analyst_workflow")
        self.assertEqual(metadata["situation_response_mode"], "DETERMINISTIC_RENDERER")
        self.assertEqual(metadata["situation_provider_mode"], "NO_PROVIDER")
        self.assertTrue(metadata["situation_zero_provider"])

    def test_existing_route_metadata_preserved(self) -> None:
        from backend.copilot import route_dispatcher

        ctx = route_dispatcher.RouteDispatchContext(message="what changed?", target_language="en")
        metadata = route_dispatcher.decision_metadata(route_dispatcher.dispatch(ctx))

        for key in (
            "route_dispatcher_used",
            "route_id",
            "route_priority",
            "route_reason",
            "route_signals",
            "provider_allowed",
            "translator_allowed",
        ):
            self.assertIn(key, metadata)

    def test_service_response_metadata_contains_classifier_fields(self) -> None:
        principal, conv_id = setup_golden_tenant("situation-classifier")
        result = run_golden_transcript(
            self,
            "situation-classifier",
            [
                GoldenTurn(
                    user="what changed?",
                    expected_provider_call_count=0,
                    expected_provider_planning_called=False,
                    expected_provider_final_called=False,
                    expected_translator_called=False,
                )
            ],
            principal=principal,
            conversation_id=conv_id,
            language="en",
        )
        response = result.turns[-1].response
        audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]

        for key in (
            "situation_classifier_used",
            "situation_id",
            "situation_family",
            "situation_response_mode",
            "situation_provider_mode",
            "situation_zero_provider",
        ):
            self.assertIn(key, response.metadata or {}, response.metadata)
            self.assertIn(key, audit, audit)


if __name__ == "__main__":
    unittest.main()
