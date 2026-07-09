from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-multilingual-lock.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


class MultilingualResponseLanguageLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "multilingual-lock"
        cls.username = "multilingual-user"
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
                "scan_id": "multilingual-scan",
                "timestamp": "2026-07-02T00:00:00+00:00",
                "source": "local",
                "summary": {"critical": 2, "high": 1, "medium": 1, "low": 0},
                "files": [
                    {"name": "critical.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 99}},
                    {"name": "critical.yaml", "findings": [{"type": "private_key"}], "risk": {"level": "CRITICAL", "score": 95}},
                    {"name": "medium.json", "findings": [{"type": "pii"}], "risk": {"level": "MEDIUM", "score": 55}},
                ],
            },
        )
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def _post(self, message: str, selected_language: str, *, source: str | None = None) -> dict:
        payload = {"message": message, "scan_id": "multilingual-scan", "selected_language": selected_language}
        if source:
            payload["selected_language_source"] = source
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner should not be called"))):
            response = self.client.post("/api/v1/copilot/chat", headers=self.headers, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_legacy_az_selected_english_count_query_returns_english(self):
        data = self._post("how many critical alerts?", "az")
        self.assertEqual(data["language"], "en")
        self.assertIn("CRITICAL", data["answer"])
        self.assertIn("According to the latest scan", data["answer"])

    def test_legacy_en_selected_azerbaijani_count_query_returns_azerbaijani(self):
        data = self._post("Ne\u00e7\u0259 \u0259d\u0259d medium tap\u0131nt\u0131 var?", "en")
        self.assertEqual(data["language"], "az")
        self.assertIn("MEDIUM", data["answer"])

    def test_legacy_ru_selected_mixed_posture_query_returns_current_language(self):
        data = self._post("posture score ne\u00e7\u0259dir?", "ru")
        self.assertEqual(data["language"], "az")
        self.assertIn("DSPM t\u0259hl\u00fck\u0259sizlik bal\u0131", data["answer"])

    def test_legacy_russian_selector_does_not_override_clear_english_capability(self):
        data = self._post("what can you do", "ru")
        self.assertEqual(data["language"], "en")
        self.assertIn("I can", data["answer"])
        self.assertNotIn("Supported:", data["answer"])

    def test_explicit_russian_selector_applies_to_ambiguous_input(self):
        data = self._post("ok", "ru", source="explicit_user_selection")
        self.assertEqual(data["language"], "ru")

    def test_no_language_failure_text_is_visible(self):
        data = self._post("hello", "ru")
        self.assertEqual(data["language"], "en")
        lowered = data["answer"].lower()
        self.assertNotIn("translation failed", lowered)
        self.assertNotIn("cannot answer in azerbaijani", lowered)


if __name__ == "__main__":
    unittest.main()
