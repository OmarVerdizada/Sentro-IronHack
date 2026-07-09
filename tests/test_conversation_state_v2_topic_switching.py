from __future__ import annotations

import json
import unittest

from backend.copilot.session_context import load_session_context, save_session_context
from backend.store import read_audit_log
from tests._canonical_answer_harness import SCAN_ID, chat, run, setup_tenant


class ConversationStateV2TopicSwitchingTests(unittest.TestCase):
    def _ctx(self, principal, conv_id: str) -> dict:
        return run(load_session_context(principal, conv_id)) or {}

    def _state(self, principal, conv_id: str) -> dict:
        state = self._ctx(principal, conv_id).get("conversation_state_v2")
        self.assertIsInstance(state, dict)
        return state

    def _audit(self, principal) -> dict:
        return read_audit_log(principal.tenant_id, limit=1)[0]["detail"]

    def _assert_zero_provider(self, principal) -> dict:
        audit = self._audit(principal)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        return audit

    def test_typed_state_loads_legacy_dict(self):
        from backend.copilot.conversation_state import ConversationState

        legacy = {
            "current_item": {"id": "f1", "name": "critical.env", "severity": "CRITICAL", "risk_score": 99},
            "last_shown_items": [
                {"id": "f1", "name": "critical.env", "severity": "CRITICAL", "risk_score": 99}
            ],
            "last_answer_structured_payload": {
                "answer_type": "finding_list",
                "scan_id": SCAN_ID,
                "items": [{"id": "f1", "name": "critical.env", "severity": "CRITICAL"}],
            },
            "last_requested_severity": "CRITICAL",
            "last_artifact_id": "artifact-1",
            "last_artifact_name": "report.pdf",
            "last_artifact_url": "http://127.0.0.1:8000/api/v1/copilot/artifacts/artifact-1",
            "last_artifact_type": "pdf",
        }
        state = ConversationState.from_legacy_context(legacy)
        round_trip = state.to_legacy_context({})

        self.assertEqual(state.selected_finding.name, "critical.env")
        self.assertEqual(state.last_shown_items.items[0].severity, "CRITICAL")
        self.assertEqual(state.last_answer.answer_type, "finding_list")
        self.assertEqual(state.last_artifact.id, "artifact-1")
        self.assertEqual(round_trip["last_requested_severity"], "CRITICAL")
        self.assertEqual(round_trip["last_artifact_id"], "artifact-1")
        self.assertIn("conversation_state_v2", round_trip)

    def test_cancel_clears_active_artifact_focus(self):
        p, conv_id = setup_tenant("state-artifact")
        artifact = {
            "artifact_id": "artifact-state-v2",
            "filename": "state-v2-report.pdf",
            "type": "pdf",
            "download_url": "/api/v1/copilot/artifacts/artifact-state-v2",
            "source_scan_id": SCAN_ID,
        }
        run(
            save_session_context(
                p,
                conv_id,
                {
                    "version": 1,
                    "conversation_id": conv_id,
                    "tenant_id": p.tenant_id,
                    "user_id": p.subject,
                    "selected_language": "az",
                    "latest_artifact": artifact,
                    "last_artifact_filter": "CRITICAL",
                },
            )
        )

        first = chat(p, conv_id, "full link ver", language="az")
        self.assertEqual(first.task_type, "artifact_link")
        self.assertIn("artifact-state-v2", first.answer)
        self._assert_zero_provider(p)

        cancel = chat(p, conv_id, "yaxşı bunu boş verək", language="az")
        self.assertEqual(cancel.task_type, "cancel_current_topic")
        self._assert_zero_provider(p)
        self.assertIsNone(self._state(p, conv_id).get("last_artifact"))

        second = chat(p, conv_id, "full link ver", language="az")
        self.assertEqual(second.task_type, "artifact_link_missing")
        self.assertNotIn("artifact-state-v2", second.answer)
        self._assert_zero_provider(p)

    def test_topic_switch_prevents_selected_finding_hijack(self):
        p, conv_id = setup_tenant("state-topic")
        chat(p, conv_id, "show 1 medium finding", language="az")

        response = chat(p, conv_id, "ümumiyyətlə nə məsləhət görürsən?", language="az")
        self.assertEqual(response.task_type, "general_scope_advice")
        self.assertNotIn("medium_1.txt", response.answer)
        audit = self._assert_zero_provider(p)
        self.assertTrue(audit.get("topic_switch_detected"), audit)
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_count_scope_drives_bunlar_haqqinda(self):
        p, conv_id = setup_tenant("state-scope")
        chat(p, conv_id, "neçə ədəd medium və low tapıntı var", language="az")
        state = self._state(p, conv_id)
        self.assertEqual(state.get("last_count_scope", {}).get("severities"), ["MEDIUM", "LOW"])

        response = chat(p, conv_id, "bunlar haqqında step by step başa sal", language="az")
        self.assertEqual(response.task_type, "aggregate_scope_remediation")
        self.assertIn("MEDIUM", response.answer)
        self.assertIn("LOW", response.answer)
        self.assertNotIn("critical_1.env", response.answer)
        audit = self._assert_zero_provider(p)
        self.assertTrue(audit.get("count_scope_used"), audit)
        self.assertFalse(audit.get("selected_finding_used"), audit)

    def test_ondan_riskiest_uses_shown_list(self):
        p, conv_id = setup_tenant("state-riskiest")
        chat(p, conv_id, "show 3 critical findings", language="az")

        response = chat(p, conv_id, "onlardan ən risklisi hansıdır?", language="az")
        self.assertEqual(response.task_type, "riskiest_item")
        self.assertIn("Skan:", response.answer)
        self.assertIn("Metrik:", response.answer)
        audit = self._assert_zero_provider(p)
        self.assertTrue(audit.get("selected_finding_used"), audit)

    def test_previous_answer_condense_uses_answer_state(self):
        p, conv_id = setup_tenant("state-condense")
        chat(p, conv_id, "show 3 critical findings", language="az")

        response = chat(p, conv_id, "əvvəlki cavabı qısa de", language="az")
        self.assertEqual(response.task_type, "condense_previous")
        self._assert_zero_provider(p)
        state = self._state(p, conv_id)
        self.assertEqual(state.get("last_answer", {}).get("answer_type"), "condense_previous")
        self.assertEqual(state.get("preferences", {}).get("preferred_verbosity"), "short")

    def test_manager_and_technical_preferences_are_typed(self):
        p, conv_id = setup_tenant("state-pref")
        chat(p, conv_id, "show 1 critical finding", language="az")

        manager = chat(p, conv_id, "manager üçün summary ver", language="az")
        self.assertEqual(manager.task_type, "manager_summary")
        self.assertEqual(self._state(p, conv_id).get("preferences", {}).get("preferred_framing"), "manager")

        technical = chat(p, conv_id, "technical remediation ver", language="az")
        self.assertEqual(technical.task_type, "technical_remediation")
        self.assertEqual(self._state(p, conv_id).get("preferences", {}).get("preferred_framing"), "technical")
        self._assert_zero_provider(p)

    def test_wrong_route_complaint_uses_failed_scope_context(self):
        p, conv_id = setup_tenant("state-complaint")
        chat(p, conv_id, "medium və low neçədir", language="az")
        chat(p, conv_id, "bunlar haqqında step by step başa sal", language="az")

        response = chat(
            p,
            conv_id,
            "mənə tapıntı göstər demədim e ümumi məsləhət istədim",
            language="az",
        )
        self.assertEqual(response.task_type, "aggregate_scope_remediation")
        self.assertIn("konkret tapıntı", response.answer)
        self.assertIn("MEDIUM", response.answer)
        audit = self._assert_zero_provider(p)
        self.assertTrue(audit.get("count_scope_used"), audit)
        self.assertFalse(audit.get("selected_finding_used"), audit)
        state = self._state(p, conv_id)
        self.assertEqual(state.get("last_failed_route"), "selected_finding_hijack")

    def test_no_raw_secret_like_values_are_stored(self):
        p, conv_id = setup_tenant("state-secret")
        chat(p, conv_id, "show 1 critical finding", language="az")

        ctx_text = json.dumps(self._ctx(p, conv_id), ensure_ascii=False)
        self.assertNotIn("sk_live_1234567890", ctx_text)
        self.assertNotIn("raw secret value", ctx_text)


if __name__ == "__main__":
    unittest.main()
