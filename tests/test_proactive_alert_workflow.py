from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-proactive.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


class ProactiveAlertWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "proactive-workflow"
        cls.username = "proactive-user"
        try:
            create_tenant(cls.tenant_id, cls.tenant_id)
        except Exception:
            pass
        try:
            create_user(cls.username, hash_password("Password123"), "viewer", cls.tenant_id, cls.username)
        except Exception:
            pass
        save_scan_history(
            cls.tenant_id,
            {
                "scan_id": "proactive-prev",
                "timestamp": "2026-07-01T00:00:00+00:00",
                "summary": {"critical": 1, "high": 1, "medium": 0, "low": 0},
                "files": [
                    {"name": "old.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 90}},
                ],
            },
        )
        save_scan_history(
            cls.tenant_id,
            {
                "scan_id": "proactive-current",
                "timestamp": "2026-07-02T00:00:00+00:00",
                "summary": {"critical": 2, "high": 1, "medium": 1, "low": 0},
                "files": [
                    {"name": "old.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 90}},
                    {"name": "new-key.pem", "findings": [{"type": "private_key"}], "risk": {"level": "CRITICAL", "score": 99}},
                    {"name": "pii.csv", "findings": [{"type": "email"}], "risk": {"level": "HIGH", "score": 81}},
                    {"name": "notes.txt", "findings": [{"type": "confidential_keyword"}], "risk": {"level": "MEDIUM", "score": 44}},
                ],
            },
        )
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def test_azerbaijani_proactive_alert_uses_dashboard_data_without_provider(self):
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner should not be called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=self.headers,
                json={
                    "message": "yeni riskler barede proaktiv xeberdarliq gonder",
                    "scan_id": "proactive-current",
                    "selected_language": "az",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        answer = data["answer"]
        self.assertEqual(data["intent"], "proactive_alert_request")
        self.assertEqual(data["language"], "az")
        self.assertIn("Proaktiv", answer)
        self.assertIn("CRITICAL", answer)
        self.assertIn("2", answer)
        self.assertIn("HIGH", answer)
        self.assertIn("email/Slack/push", answer)
        self.assertNotIn("Azərbayc", answer.splitlines()[0])
        self.assertNotIn("The local AI model is temporarily unavailable", answer)
        self.assertNotIn("sent", answer.lower())
        latest = read_audit_log(self.tenant_id, limit=1)[-1]["detail"]
        self.assertEqual(latest.get("intent"), "proactive_alert_request")
        self.assertEqual(latest.get("provider_call_count"), 0)

    def test_repeated_proactive_alert_works_when_model_health_is_unhealthy(self):
        unhealthy = type("Health", (), {"status": "model_500", "is_healthy": False})()
        with patch("backend.copilot.service.check_ollama_model_health", new=AsyncMock(return_value=unhealthy)), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner should not be called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=self.headers,
                json={
                    "message": "yeni riskler barede proaktiv xeberdarliq gonder",
                    "scan_id": "proactive-current",
                    "selected_language": "az",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("model", response.json()["answer"].lower())


if __name__ == "__main__":
    unittest.main()
