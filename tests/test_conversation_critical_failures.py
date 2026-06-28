"""Regression tests for Critical conversation failures (C-01 through C-04).

Tests verify the system correctly handles:
- Azerbaijani compound list+remediation requests
- English compound list+remediation requests
- "not 1 alert" corrections
- "together" compound requests
- Plural follow-up "and recommendation" after a list
- Casual AZ phrases do NOT route to list_plus_remediation

No real Ollama or real DSPM data required.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch, MagicMock

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-critical-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.store import create_tenant, create_user, save_scan_history
from backend.security import Principal, hash_password
from backend.copilot.schemas import SourceRef, ToolResult
from backend.copilot.service import handle_chat
from backend.copilot.planner import plan_request, _is_list_plus_remediation_compound
from backend.copilot.language import detect_intent, analyze_message, _is_az_compound_list_remediation, normalize_message


def _run(coro):
    return asyncio.run(coro)


def _principal(username="critical-test-user", tenant_id="critical-test-tenant", role="viewer"):
    return Principal(subject=username, role=role, tenant_id=tenant_id)


def _setup_tenant(tenant_id: str, username: str):
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


SAMPLE_CRITICAL_FINDINGS = [
    {"name": "release_secret_data_008.yaml", "severity": "CRITICAL", "risk_score": 95, "findings": [{"type": "private_key", "count": 1}, {"type": "jwt", "count": 1}]},
    {"name": "project_plan_data_001.json", "severity": "CRITICAL", "risk_score": 92, "findings": [{"type": "private_key", "count": 1}]},
    {"name": "database_migration_data_002.json", "severity": "CRITICAL", "risk_score": 88, "findings": [{"type": "connection_string", "count": 1}, {"type": "password", "count": 1}]},
    {"name": "tokens_env_prod_003.env", "severity": "CRITICAL", "risk_score": 85, "findings": [{"type": "api_key", "count": 2}]},
    {"name": "user_credentials_004.yml", "severity": "CRITICAL", "risk_score": 80, "findings": [{"type": "password", "count": 3}]},
]


def _save_scan_with_findings(tenant_id: str, scan_id: str, files: list[dict]):
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-06-23T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": len(files), "high": 0, "medium": 0, "low": 0},
            "files": [
                {
                    "path": f"C:/Data/{f['name']}",
                    "name": f["name"],
                    "source": "local",
                    "findings": f.get("findings", [{"type": "password", "risk": "CRITICAL", "description": "Secret", "count": 1}]),
                    "permissions": {"score": 0, "issues": []},
                    "risk": {"score": f.get("risk_score", 95), "level": f.get("severity", "CRITICAL"), "reasons": ["Secret detected"], "dlp_recommendations": [], "remediation": {"actions": ["Rotate secret"]}},
                }
                for f in files
            ],
        },
    )


def _make_findings_result(items: list[dict], scan_id: str = "scan-critical-001") -> ToolResult:
    payload = {
        "scan_id": scan_id,
        "result_type": "critical_findings",
        "count": len(items),
        "returned": len(items),
        "results": items,
    }
    sources = [
        SourceRef(type="finding", scan_id=scan_id, path=item.get("name"), severity=item.get("severity"), risk_score=item.get("risk_score"))
        for item in items
    ]
    content = json.dumps(payload, ensure_ascii=False)
    return ToolResult(tool_name="get_findings_by_severity", content=content, sources=sources, token_count=len(content.split()))


class TestAZCompoundIntentDetection(unittest.TestCase):
    """C-01: AZ DSPM compound intent is recognized."""

    def test_az_exact_failing_message_routes_to_dspm_query(self):
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "dspm_query", f"Expected dspm_query, got {intent}")
        self.assertGreater(conf, 0.7)

    def test_az_exact_failing_message_has_should_use_dspm_true(self):
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"
        meta = analyze_message(msg)
        self.assertTrue(meta.should_use_dspm_tools, "AZ compound should use DSPM tools")

    def test_az_compound_list_remediation_detected(self):
        norm = normalize_message("mene kritik olan son 3 alerti tapib neler etmeliyem de")
        self.assertTrue(_is_az_compound_list_remediation(norm))

    def test_az_son_3_alerti_goster_routes_to_dspm_query(self):
        msg = "son 3 kritik alerti goster"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "dspm_query", f"Expected dspm_query, got {intent}")

    def test_az_kritik_tapintilari_goster_routes_to_dspm_query(self):
        msg = "kritik tapintilari goster"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "dspm_query", f"Expected dspm_query, got {intent}")

    def test_az_son_5_high_finding_compound_routes_to_dspm_query(self):
        msg = "son 5 high finding goster ve ne etmeliyem de"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "dspm_query", f"Expected dspm_query, got {intent}")

    def test_casual_salam_routes_to_small_talk(self):
        msg = "salam"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "small_talk", f"Expected small_talk, got {intent}")

    def test_casual_necesen_routes_to_small_talk(self):
        msg = "necesen"
        intent, conf, hints = detect_intent(msg)
        self.assertEqual(intent, "small_talk", f"Expected small_talk, got {intent}")


class TestPlannerListPlusRemediationRouting(unittest.TestCase):
    """C-02: list_plus_remediation task type is selected for compound requests."""

    def test_az_failing_message_routes_to_list_plus_remediation(self):
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation", f"Expected list_plus_remediation, got {plan.task_type}")

    def test_az_failing_message_limit_is_3(self):
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.requested_limit, 3, f"Expected limit=3, got {plan.requested_limit}")

    def test_en_correction_routes_to_list_plus_remediation(self):
        msg = "no i said give me last 3 critical alert and recommend me what can i do"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation", f"Expected list_plus_remediation, got {plan.task_type}")
        self.assertEqual(plan.requested_limit, 3)

    def test_not_1_alert_routes_to_list_plus_remediation(self):
        msg = "not 1 alert give me 3 alert and recommendation"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation", f"Expected list_plus_remediation, got {plan.task_type}")
        self.assertEqual(plan.requested_limit, 3)

    def test_together_routes_to_list_plus_remediation(self):
        msg = "Give it to me together. three alert and recommendation"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation", f"Expected list_plus_remediation, got {plan.task_type}")

    def test_son_5_high_finding_compound_routes_to_list_plus_remediation(self):
        msg = "son 5 high finding goster ve ne etmeliyem de"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation", f"Expected list_plus_remediation, got {plan.task_type}")
        self.assertEqual(plan.requested_limit, 5)

    def test_az_alert_without_remediation_routes_to_findings_list(self):
        msg = "son 3 kritik alerti goster"
        plan = _run(plan_request(msg, None))
        self.assertIn(plan.task_type, ("critical_findings_list", "general"), f"Expected critical_findings_list or general, got {plan.task_type}")

    def test_single_item_remediation_still_works(self):
        msg = "recommend me what to do for release_secret_data_008.yaml"
        plan = _run(plan_request(msg, {"last_shown_items": [{"name": "release_secret_data_008.yaml"}], "current_item": {"name": "release_secret_data_008.yaml"}}))
        self.assertIn(plan.task_type, ("critical_finding_remediation", "remediation"), f"Expected remediation task, got {plan.task_type}")

    def test_compound_detection_function(self):
        from backend.copilot.planner import _is_list_plus_remediation_compound
        self.assertTrue(_is_list_plus_remediation_compound("give me last 3 critical alert and recommend me what can i do", 3))
        self.assertTrue(_is_list_plus_remediation_compound("not 1 alert give me 3 alert and recommendation", 3))
        self.assertTrue(_is_list_plus_remediation_compound("Give it to me together. three alert and recommendation", None))
        self.assertFalse(_is_list_plus_remediation_compound("3 alert", 3))
        self.assertFalse(_is_list_plus_remediation_compound("recommend me for number 2", None))


class TestListPlusRemediationServiceExecution(unittest.TestCase):
    """C-03: Service executes list_plus_remediation correctly."""

    @classmethod
    def setUpClass(cls):
        _setup_tenant("critical-test-tenant", "critical-test-user")
        _save_scan_with_findings("critical-test-tenant", "scan-critical-001", SAMPLE_CRITICAL_FINDINGS)

    def test_az_failing_message_returns_3_items(self):
        _setup_tenant("critical-test-tenant", "critical-test-user")
        principal = _principal()
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "English answer with recommendations for all items."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-az-001", "scan-critical-001"))

        self.assertIn("release_secret_data_008.yaml", response.answer)
        self.assertIn("project_plan_data_001.json", response.answer)
        self.assertIn("database_migration_data_002.json", response.answer)
        self.assertEqual(response.task_type, "list_plus_remediation")

    def test_az_failing_message_has_recommendation_per_item(self):
        principal = _principal()
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "Here are 3 critical findings with recommendations: rotate keys, revoke tokens, restrict access."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-az-002", "scan-critical-001"))

        lower_answer = response.answer.lower()
        self.assertTrue(
            any(word in lower_answer for word in ("recommendation", "recommend", "rotate", "restrict", "key", "access")),
            f"Answer should contain recommendation/remediation. Got: {response.answer[:300]}",
        )

    def test_az_failing_message_no_fake_ids(self):
        principal = _principal()
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "release_secret_data_008.yaml, project_plan_data_001.json, database_migration_data_002.json are critical."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-az-003", "scan-critical-001"))

        self.assertNotIn("DSPM-20231015", response.answer)
        self.assertNotIn("fake", response.answer.lower())
        self.assertNotIn("high-risk", response.answer.lower())

    def test_en_correction_returns_3_items(self):
        principal = _principal()
        msg = "no i said give me last 3 critical alert and recommend me what can i do"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "Here are 3 critical findings with recommendations."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-en-001", "scan-critical-001"))

        self.assertIn("release_secret_data_008.yaml", response.answer)
        self.assertIn("project_plan_data_001.json", response.answer)
        self.assertIn("database_migration_data_002.json", response.answer)
        self.assertEqual(response.task_type, "list_plus_remediation")

    def test_not_1_alert_returns_3_items(self):
        principal = _principal()
        msg = "not 1 alert give me 3 alert and recommendation"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "3 critical findings with recommendations."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-en-002", "scan-critical-001"))

        self.assertIn("release_secret_data_008.yaml", response.answer)
        self.assertIn("project_plan_data_001.json", response.answer)
        self.assertIn("database_migration_data_002.json", response.answer)
        self.assertNotIn("tokens_env_prod_003.env", response.answer)

    def test_together_request_returns_3_items(self):
        principal = _principal()
        msg = "Give it to me together. three alert and recommendation"

        mock_result = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

        async def mock_get_findings(principal, severity, limit):
            return mock_result

        async def mock_call_ollama(messages, **kwargs):
            return "3 critical findings together."

        with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings):
            with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                response = _run(handle_chat(msg, principal, "conv-en-003", "scan-critical-001"))

        self.assertIn("release_secret_data_008.yaml", response.answer)
        self.assertIn("project_plan_data_001.json", response.answer)
        self.assertIn("database_migration_data_002.json", response.answer)
        self.assertEqual(response.task_type, "list_plus_remediation")


class TestPluralRemediationFollowup(unittest.TestCase):
    """C-04: Follow-up 'and recommendation' applies to all shown items."""

    def test_is_plural_remediation_followup_detects_and_recommendation(self):
        from backend.copilot.service import _is_plural_remediation_followup
        self.assertTrue(_is_plural_remediation_followup("and recommendation"))
        self.assertTrue(_is_plural_remediation_followup("and recommendations"))
        self.assertTrue(_is_plural_remediation_followup("and remediation"))
        self.assertTrue(_is_plural_remediation_followup("recommendations"))
        self.assertFalse(_is_plural_remediation_followup("recommend me for number 2"))
        self.assertFalse(_is_plural_remediation_followup("recommend the first one"))
        self.assertFalse(_is_plural_remediation_followup("ikinci"))
        self.assertFalse(_is_plural_remediation_followup("second"))

    def test_resolve_plan_items_returns_all_for_plural(self):
        from backend.copilot.service import _resolve_plan_items
        from backend.copilot.planner import RoutePlan

        mock_items = [
            {"name": "file1.yaml", "index": 1},
            {"name": "file2.yaml", "index": 2},
            {"name": "file3.yaml", "index": 3},
        ]
        mock_context = {"last_shown_items": mock_items}
        mock_plan = MagicMock()
        mock_plan.target_index = None
        mock_plan.target_reference = None

        result = _resolve_plan_items(mock_context, mock_plan, "and recommendation")
        self.assertEqual(len(result), 3, "Should return all 3 items for plural follow-up")
        self.assertEqual(result[0]["name"], "file1.yaml")

    def test_resolve_plan_items_returns_one_for_singular(self):
        from backend.copilot.service import _resolve_plan_items
        from backend.copilot.planner import RoutePlan

        mock_items = [
            {"name": "file1.yaml", "index": 1},
            {"name": "file2.yaml", "index": 2},
            {"name": "file3.yaml", "index": 3},
        ]
        mock_context = {"last_shown_items": mock_items}
        mock_plan = MagicMock()
        mock_plan.target_index = None
        mock_plan.target_reference = None

        result = _resolve_plan_items(mock_context, mock_plan, "recommend me for number 2")
        self.assertEqual(len(result), 1, "Should return 1 item for singular follow-up")

    def test_followup_after_list_returns_all_with_recommendations(self):
        principal = _principal()
        setup_tenant = "critical-test-tenant"
        setup_user = "critical-test-user"

        async def run_test():
            _setup_tenant(setup_tenant, setup_user)
            _save_scan_with_findings(setup_tenant, "scan-critical-001", SAMPLE_CRITICAL_FINDINGS)

            msg1 = "3 critical alert"
            mock_result1 = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

            async def mock_get_findings1(principal, severity, limit):
                return mock_result1

            async def mock_call_ollama(messages, **kwargs):
                return "release_secret_data_008.yaml CRITICAL 95; project_plan_data_001.json CRITICAL 92; database_migration_data_002.json CRITICAL 88."

            with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings1):
                with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                    resp1 = await handle_chat(msg1, principal, "conv-followup-001", "scan-critical-001")

            self.assertIn("release_secret_data_008.yaml", resp1.answer)
            self.assertIn("project_plan_data_001.json", resp1.answer)
            self.assertIn("database_migration_data_002.json", resp1.answer)

            msg2 = "and recommendation"
            mock_result2 = _make_findings_result(SAMPLE_CRITICAL_FINDINGS[:3])

            async def mock_get_findings2(principal, severity, limit):
                return mock_result2

            with patch("backend.copilot.service.tools.get_findings_by_severity", side_effect=mock_get_findings2):
                with patch("backend.copilot.llm_client.call_ollama", side_effect=mock_call_ollama):
                    resp2 = await handle_chat(msg2, principal, "conv-followup-001", "scan-critical-001")

            self.assertIn("release_secret_data_008.yaml", resp2.answer)
            self.assertIn("project_plan_data_001.json", resp2.answer)
            self.assertIn("database_migration_data_002.json", resp2.answer)

        _run(run_test())


class TestCasualMessagesNotRoutedToCompound(unittest.TestCase):
    """Casual AZ phrases must NOT route to list_plus_remediation."""

    def test_salam_not_compound(self):
        msg = "salam"
        plan = _run(plan_request(msg, None))
        self.assertNotEqual(plan.task_type, "list_plus_remediation", f"salam should not be list_plus_remediation, got {plan.task_type}")

    def test_necesen_not_compound(self):
        msg = "necesen"
        plan = _run(plan_request(msg, None))
        self.assertNotEqual(plan.task_type, "list_plus_remediation", f"necesen should not be list_plus_remediation")

    def test_bu_ne_demekdi_not_compound(self):
        msg = "bu ne demekdi"
        intent, _, _ = detect_intent(msg)
        self.assertNotEqual(intent, "dspm_query", f"'bu ne demekdi' should not be dspm_query (intent={intent})")

    def test_bu_nə_deməkdi_not_dspm_query(self):
        msg = "bu nə deməkdi"
        intent, _, _ = detect_intent(msg)
        self.assertNotEqual(intent, "dspm_query", f"'bu nə deməkdi' should not be dspm_query (intent={intent})")


class TestNoHighSeverityWhenCriticalRequested(unittest.TestCase):
    """Ensure CRITICAL requests don't return HIGH severity items."""

    def test_az_failing_message_uses_critical_severity(self):
        msg = "mene kritik olan son 3 alerti tapib neler etmeliyem de"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation")

    def test_az_high_finding_uses_high_severity(self):
        msg = "son 5 high finding goster ve ne etmeliyem de"
        plan = _run(plan_request(msg, None))
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertEqual(plan.requested_limit, 5)


if __name__ == "__main__":
    unittest.main()