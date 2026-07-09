from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-prompt2-fastpaths.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.intent_router import route_message  # noqa: E402
from backend.copilot.llm_client import LLMError  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history  # noqa: E402


DASHBOARD_PREFIXES = (
    "DSPM dashboardına əsasən",
    "Dashboard məlumatlarına əsasən",
    "Mövcud dashboard məlumatlarına əsasən",
    "According to the DSPM dashboard",
    "dashboardına əsasən",
)


def _headers(tenant_id: str) -> dict[str, str]:
    init_db()
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    return {"Authorization": f"Bearer {create_token(username, 'viewer', tenant_id)}"}


def _save_medium_scan(tenant_id: str) -> None:
    files = [
        {
            "path": f"C:/Prompt2/medium_{index}.txt",
            "name": f"medium_{index}.txt",
            "source": "local",
            "findings": [{"type": "pii", "risk": "MEDIUM", "description": "Medium finding", "count": 1}],
            "risk": {"score": 50 + index, "level": "MEDIUM", "reasons": ["PII"], "remediation": {"actions": ["Review access"]}},
        }
        for index in range(1, 4)
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": 0, "medium": len(files), "low": 0},
            "files": files,
        },
    )


class Prompt2FastPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_deterministic(self, tenant_id: str, message: str, *, save_scan: bool = False) -> tuple[dict, dict]:
        headers = _headers(tenant_id)
        if save_scan:
            _save_medium_scan(tenant_id)
        with patch("backend.copilot.service.plan_request", new=AsyncMock(side_effect=AssertionError(f"Planner called for {message!r}"))), \
             patch("backend.copilot.service.execute_tools", new=AsyncMock(side_effect=AssertionError(f"execute_tools called for {message!r}"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Provider called for {message!r}"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Planner provider called for {message!r}"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Language provider called for {message!r}"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        return response.json(), audit

    def _assert_no_dashboard_prefix(self, answer: str) -> None:
        for phrase in DASHBOARD_PREFIXES:
            self.assertNotIn(phrase, answer)

    def test_salam_is_greeting_not_status(self):
        route = route_message("salam")
        self.assertEqual(route.intent, "greeting")

        payload, _audit = self._post_deterministic("prompt2-salam", "salam")

        self.assertIn("Salam", payload["answer"])
        self.assertFalse(payload["answer"].startswith("Yaxşıyam"), payload["answer"])
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_necesen_unicode_is_status(self):
        message = "necəsən"
        route = route_message(message)
        self.assertEqual(route.intent, "small_talk_status")

        payload, _audit = self._post_deterministic("prompt2-necesen-unicode", message)

        self.assertEqual(payload["intent"], "small_talk")
        self.assertEqual(payload["task_type"], "small_talk")
        self.assertIn("Yaxşıyam", payload["answer"])
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_necesen_ascii_is_status(self):
        route = route_message("necesen")
        self.assertEqual(route.intent, "small_talk_status")

        payload, _audit = self._post_deterministic("prompt2-necesen-ascii", "necesen")

        self.assertEqual(payload["intent"], "small_talk")
        self.assertEqual(payload["task_type"], "small_talk")
        self.assertIn("Yaxşıyam", payload["answer"])
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_mixed_greeting_status(self):
        route = route_message("salam necəsən")
        self.assertEqual(route.intent, "greeting_status")

        payload, _audit = self._post_deterministic("prompt2-mixed-greeting-status", "salam necəsən")

        self.assertEqual(payload["intent"], "small_talk")
        self.assertEqual(payload["task_type"], "small_talk")
        self.assertIn("Salam", payload["answer"])
        self.assertIn("yaxşıyam", payload["answer"].lower())
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_capability_still_zero_provider(self):
        payload, _audit = self._post_deterministic("prompt2-capability", "nələr edəbilirsən?")

        self.assertIn(payload["intent"], {"capability", "capability_help"})
        self.assertIn("DSPM", payload["answer"])
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_5_plus_5_direct_answer(self):
        payload, _audit = self._post_deterministic("prompt2-arithmetic", "5+5")

        self.assertEqual(payload["answer"].strip(), "10")
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_azerbaijani_arithmetic_direct_answer(self):
        payload, _audit = self._post_deterministic("prompt2-az-arithmetic", "5 üstəgəl 5")

        self.assertIn("10", payload["answer"])
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_general_2fa_has_no_dashboard_prefix_or_tools(self):
        tenant_id = "prompt2-general-2fa"
        headers = _headers(tenant_id)
        with patch("backend.copilot.service.execute_tools", new=AsyncMock(side_effect=AssertionError("Tools called for general question"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=LLMError("offline", "TEST_OFFLINE"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=LLMError("offline", "TEST_OFFLINE"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=LLMError("offline", "TEST_OFFLINE"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": "what is 2FA?", "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_azerbaijan_capital_has_no_dashboard_prefix_or_tools(self):
        tenant_id = "prompt2-capital"
        headers = _headers(tenant_id)
        with patch("backend.copilot.service.execute_tools", new=AsyncMock(side_effect=AssertionError("Tools called for general question"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(return_value="Bakı Azərbaycanın paytaxtıdır.")), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=LLMError("offline", "TEST_OFFLINE"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=LLMError("offline", "TEST_OFFLINE"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": "Azərbaycanın paytaxtı haradır?", "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertIn("Bakı", payload["answer"])
        self.assertEqual(payload["tools_used"], [])
        self._assert_no_dashboard_prefix(payload["answer"])

    def test_dashboard_medium_count_still_uses_dashboard_data(self):
        payload, _audit = self._post_deterministic(
            "prompt2-medium-count",
            "neçə ədəd medium tapıntı var?",
            save_scan=True,
        )

        self.assertEqual(payload["task_type"], "severity_count")
        self.assertIn("3", payload["answer"])
        self.assertIn("MEDIUM", payload["answer"])
        self.assertTrue(payload["tools_used"])


if __name__ == "__main__":
    unittest.main()
