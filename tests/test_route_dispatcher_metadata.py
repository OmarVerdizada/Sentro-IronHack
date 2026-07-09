from __future__ import annotations

import unittest

from backend.store import read_audit_log
from tests.golden.harness import GoldenTurn, run_golden_transcript, setup_golden_tenant


class RouteDispatcherMetadataTests(unittest.TestCase):
    def _chat(self, message: str, *, tag: str = "metadata", language: str = "az"):
        principal, conv_id = setup_golden_tenant(f"dispatcher-{tag}")
        result = run_golden_transcript(
            self,
            f"dispatcher-{tag}",
            [
                GoldenTurn(
                    user=message,
                    expected_provider_call_count=0,
                    expected_provider_planning_called=False,
                    expected_provider_final_called=False,
                    expected_translator_called=False,
                )
            ],
            principal=principal,
            conversation_id=conv_id,
            language=language,
        )
        audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]
        return result.turns[-1].response, audit

    def test_dispatcher_module_exposes_typed_decision(self):
        from backend.copilot.route_dispatcher import (
            RouteCandidate,
            RouteDecision,
            RouteDispatchContext,
            RouteHandlerSpec,
            RoutePriority,
            RouteSignal,
            dispatch,
        )

        ctx = RouteDispatchContext(
            message="önçük nədir və niyə həm ingilis həm azərbaycan dilində cavab verdin?",
            target_language="az",
            legacy_context={"current_item": {"name": "critical.env"}},
        )
        decision = dispatch(ctx)

        self.assertIsInstance(RouteSignal("malformed_token"), RouteSignal)
        self.assertIsInstance(
            RouteCandidate(
                route_id="example",
                answer_type=None,
                priority=1,
                matched=False,
                reason="not used",
                signals=[],
                uses_selected_finding=False,
                uses_count_scope=False,
                uses_artifact_scope=False,
                provider_allowed=False,
                translator_allowed=False,
                requires_dspm_evidence=False,
                metadata={},
            ),
            RouteCandidate,
        )
        self.assertIsInstance(RouteHandlerSpec("example", "noop"), RouteHandlerSpec)
        self.assertIsInstance(decision, RouteDecision)
        self.assertEqual(RoutePriority.MALFORMED_OUTPUT_COMPLAINT, 100)
        self.assertEqual(decision.route_id, "malformed_output_complaint")
        self.assertFalse(decision.provider_allowed)
        self.assertFalse(decision.translator_allowed)
        self.assertFalse(decision.selected_finding_used)

    def test_response_metadata_contains_dispatch_decision(self):
        response, audit = self._chat("nə dəyişib?", tag="response-metadata")

        self.assertEqual(response.task_type, "scan_delta")
        metadata = response.metadata or {}
        for key in (
            "route_dispatcher_used",
            "route_id",
            "route_priority",
            "route_reason",
            "route_signals",
            "provider_allowed",
            "translator_allowed",
        ):
            self.assertIn(key, metadata, metadata)
            self.assertIn(key, audit, audit)
        self.assertTrue(metadata["route_dispatcher_used"])
        self.assertEqual(metadata["route_id"], "scan_delta_or_what_changed")
        self.assertEqual(audit["route_id"], "scan_delta_or_what_changed")
        self.assertFalse(metadata["provider_allowed"])
        self.assertFalse(metadata["translator_allowed"])

    def test_deterministic_dispatch_routes_keep_provider_budget_zero(self):
        messages = [
            ("önçük nədir?", "malformed_output_complaint"),
            ("niyə ingilis dilində yazdın?", "language_complaint"),
            ("full link ver", "artifact_link_or_download_help"),
            ("yaxşı bunu boş verək", "cancel_or_reset_topic"),
            ("ilk nəyi düzəldim?", "fix_now_top_risks"),
            ("nə dəyişib?", "scan_delta_or_what_changed"),
        ]
        for message, expected_route in messages:
            with self.subTest(message=message):
                response, audit = self._chat(message, tag=f"budget-{expected_route}")
                self.assertTrue(response.answer)
                self.assertEqual(audit.get("route_id"), expected_route, audit)
                self.assertEqual(audit.get("provider_call_count"), 0, audit)
                self.assertFalse(audit.get("provider_planning_called"), audit)
                self.assertFalse(audit.get("provider_final_called"), audit)
                self.assertFalse(audit.get("translator_called"), audit)


if __name__ == "__main__":
    unittest.main()
