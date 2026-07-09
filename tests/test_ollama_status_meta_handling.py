from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-ollama-meta.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


class OllamaStatusMetaHandlingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "ollama-meta"
        cls.username = "ollama-meta-user"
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
                "scan_id": "ollama-meta-scan",
                "timestamp": "2026-07-02T00:00:00+00:00",
                "files": [{"name": "secret.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 99}}],
            },
        )
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def test_ollama_is_running_is_meta_not_finding_retrieval(self):
        health = type("Health", (), {"status": "model_500", "is_healthy": False})()
        with patch("backend.copilot.service.check_ollama_model_health", new=AsyncMock(return_value=health)), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider final should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner should not be called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=self.headers,
                json={"message": "Ollama is running.", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["intent"], "ollama_status_meta")
        self.assertEqual(data["language"], "en")
        self.assertIn("Ollama", data["answer"])
        self.assertIn("model", data["answer"].lower())
        self.assertNotIn("secret.env", data["answer"])
        self.assertEqual(data["tools_used"], [])
        self.assertEqual(data["sources"], [])
        latest = read_audit_log(self.tenant_id, limit=1)[-1]["detail"]
        self.assertEqual(latest.get("intent"), "ollama_status_meta")
        self.assertEqual(latest.get("provider_call_count"), 0)


if __name__ == "__main__":
    unittest.main()
