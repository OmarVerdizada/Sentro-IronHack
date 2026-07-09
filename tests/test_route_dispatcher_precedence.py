from __future__ import annotations

import unittest

from backend.copilot.session_context import load_session_context, save_session_context
from backend.store import read_audit_log
from tests.golden.harness import GoldenTurn, run, run_golden_transcript, setup_golden_tenant


def _latest_audit(principal) -> dict:
    rows = read_audit_log(principal.tenant_id, limit=1)
    return rows[0]["detail"] if rows else {}


def _ctx(principal, conv_id: str) -> dict:
    return run(load_session_context(principal, conv_id)) or {}


def _chat(testcase: unittest.TestCase, principal, conv_id: str, message: str, language: str = "az"):
    # Reuse the golden harness provider patches by running a one-turn transcript.
    one = run_golden_transcript(
        testcase,
        "route-dispatcher-precedence",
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
    return one.turns[-1].response


def _assert_route(testcase: unittest.TestCase, principal, expected_route_id: str) -> dict:
    audit = _latest_audit(principal)
    testcase.assertTrue(audit.get("route_dispatcher_used"), audit)
    testcase.assertEqual(audit.get("route_id"), expected_route_id, audit)
    testcase.assertEqual(audit.get("provider_call_count"), 0, audit)
    testcase.assertFalse(audit.get("provider_planning_called"), audit)
    testcase.assertFalse(audit.get("provider_final_called"), audit)
    testcase.assertFalse(audit.get("translator_called"), audit)
    testcase.assertIn("route_priority", audit)
    testcase.assertIn("route_reason", audit)
    testcase.assertIn("route_signals", audit)
    return audit


class RouteDispatcherPrecedenceTests(unittest.TestCase):
    def test_malformed_beats_language_complaint(self):
        principal, conv_id = setup_golden_tenant("dispatcher-malformed")

        response = _chat(principal=principal, testcase=self, conv_id=conv_id, message="önçük nədir və niyə həm ingilis həm azərbaycan dilində cavab verdin?")

        self.assertEqual(response.task_type, "malformed_output_complaint")
        audit = _assert_route(self, principal, "malformed_output_complaint")
        self.assertEqual(audit.get("route_priority"), 100)
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_language_complaint_beats_selected_finding(self):
        principal, conv_id = setup_golden_tenant("dispatcher-language")
        _chat(self, principal, conv_id, "show 1 critical finding")

        response = _chat(self, principal, conv_id, "niyə ingilis dilində yazdın?")

        self.assertEqual(response.task_type, "language_complaint")
        audit = _assert_route(self, principal, "language_complaint")
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_cancel_beats_artifact_and_finding_context(self):
        principal, conv_id = setup_golden_tenant("dispatcher-cancel")
        artifact = {
            "artifact_id": "dispatcher-artifact",
            "filename": "dispatcher-report.pdf",
            "type": "pdf",
            "download_url": "/api/v1/copilot/artifacts/dispatcher-artifact",
            "source_scan_id": "golden-latest-scan",
        }
        run(
            save_session_context(
                principal,
                conv_id,
                {
                    "version": 1,
                    "conversation_id": conv_id,
                    "tenant_id": principal.tenant_id,
                    "user_id": principal.subject,
                    "selected_language": "az",
                    "latest_artifact": artifact,
                    "current_item": {"name": "critical_key.env", "severity": "CRITICAL"},
                    "last_item": {"name": "critical_key.env", "severity": "CRITICAL"},
                    "last_shown_items": [{"name": "critical_key.env", "severity": "CRITICAL"}],
                },
            )
        )

        response = _chat(self, principal, conv_id, "yaxşı bunu boş verək")

        self.assertEqual(response.task_type, "cancel_current_topic")
        audit = _assert_route(self, principal, "cancel_or_reset_topic")
        self.assertFalse(audit.get("artifact_scope_used"), audit)
        self.assertFalse(audit.get("selected_finding_used"), audit)
        context = _ctx(principal, conv_id)
        self.assertIsNone(context.get("latest_artifact"))
        self.assertIsNone(context.get("current_item"))

    def test_artifact_link_only_reuses_active_artifact(self):
        principal, conv_id = setup_golden_tenant("dispatcher-artifact")

        _chat(self, principal, conv_id, "sadəcə high alertlərin məlumatların pdf kimi verəbilərsən?")
        first_link = _chat(self, principal, conv_id, "full link ver")
        self.assertEqual(first_link.task_type, "artifact_link")
        first_audit = _assert_route(self, principal, "artifact_link_or_download_help")
        self.assertTrue(first_audit.get("artifact_scope_used"), first_audit)

        _chat(self, principal, conv_id, "yaxşı bunu boş verək")
        missing_link = _chat(self, principal, conv_id, "full link ver")

        self.assertEqual(missing_link.task_type, "artifact_link_missing")
        second_audit = _assert_route(self, principal, "artifact_link_or_download_help")
        self.assertFalse(second_audit.get("artifact_scope_used"), second_audit)
        self.assertNotIn("dispatcher-report.pdf", missing_link.answer or "")

    def test_count_conflict_beats_selected_finding(self):
        principal, conv_id = setup_golden_tenant("dispatcher-count-conflict")
        _chat(self, principal, conv_id, "show 1 critical finding")

        response = _chat(self, principal, conv_id, "bayaq niyə 10 dedin bəs?")

        self.assertEqual(response.task_type, "count_conflict_explanation")
        audit = _assert_route(self, principal, "count_conflict_or_why_previous_answer")
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_aggregate_scope_beats_selected_finding(self):
        principal, conv_id = setup_golden_tenant("dispatcher-aggregate")
        _chat(self, principal, conv_id, "neçə medium və low tapıntı var")

        response = _chat(self, principal, conv_id, "bunlar haqqında step by step başa sal")

        self.assertEqual(response.task_type, "aggregate_scope_remediation")
        audit = _assert_route(self, principal, "aggregate_scope_remediation")
        self.assertTrue(audit.get("count_scope_used"), audit)
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_onlardan_shown_list_beats_whole_scan_fix_now(self):
        principal, conv_id = setup_golden_tenant("dispatcher-shown-list")
        _chat(self, principal, conv_id, "show 3 critical findings")

        response = _chat(self, principal, conv_id, "onlardan ən risklisi hansıdır?")

        self.assertEqual(response.task_type, "riskiest_item")
        audit = _assert_route(self, principal, "professional_followup")
        self.assertEqual(audit.get("route_handler_name"), "professional_followup", audit)
        self.assertTrue(audit.get("selected_finding_used"), audit)

    def test_fix_now_whole_scan_route(self):
        principal, conv_id = setup_golden_tenant("dispatcher-fix-now")

        response = _chat(self, principal, conv_id, "ilk nəyi düzəldim?")

        self.assertEqual(response.task_type, "fix_now_top_risks")
        audit = _assert_route(self, principal, "fix_now_top_risks")
        self.assertTrue(audit.get("canonical_answer_used"), audit)
        self.assertEqual(audit.get("answer_type"), "fix_now_top_risks", audit)

    def test_scan_delta_route(self):
        principal, conv_id = setup_golden_tenant("dispatcher-scan-delta")

        response = _chat(self, principal, conv_id, "nə dəyişib?")

        self.assertEqual(response.task_type, "scan_delta")
        audit = _assert_route(self, principal, "scan_delta_or_what_changed")
        self.assertTrue(audit.get("canonical_answer_used"), audit)
        self.assertEqual(audit.get("answer_type"), "scan_delta", audit)


if __name__ == "__main__":
    unittest.main()
