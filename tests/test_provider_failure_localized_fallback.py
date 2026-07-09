from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-provider-fallback.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.llm_client import LLMError  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log  # noqa: E402


class ProviderFailureLocalizedFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "provider-fallback"
        cls.username = "provider-user"
        try:
            create_tenant(cls.tenant_id, cls.tenant_id)
        except Exception:
            pass
        try:
            create_user(cls.username, hash_password("Password123"), "viewer", cls.tenant_id, cls.username)
        except Exception:
            pass
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def _post_with_failing_provider(self, selected_language: str) -> dict:
        crash = LLMError("llama-server process has terminated; CUDA error: shared object initialization failed", "MODEL_CRASHED")
        messages = {
            "az": "DSPM haqq\u0131nda q\u0131sa izah yaz",
            "ru": "\u043d\u0430\u043f\u0438\u0448\u0438 \u043a\u043e\u0440\u043e\u0442\u043a\u043e \u043f\u0440\u043e DSPM",
            "en": "write a short paragraph about DSPM",
        }
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=crash)), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value='{"intent":"general","task_type":"general","requires_evidence":false,"requires_llm_final_answer":true}')):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=self.headers,
                json={
                    "message": messages[selected_language],
                    "selected_language": selected_language,
                    "selected_language_source": "explicit_user_selection",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_azerbaijani_provider_failure_is_clean_and_localized(self):
        data = self._post_with_failing_provider("az")
        answer = data["answer"]
        self.assertEqual(data["language"], "az")
        self.assertIn("DSPM", answer)
        self.assertIn("m\u0259lumat", answer.lower())
        self.assertNotIn("The local AI model is temporarily unavailable", answer)
        self.assertNotIn("llama-server", answer)
        self.assertNotIn("CUDA", answer)
        self.assertNotIn("Azərbaycan dilinə uyğunlaşdırılmış cavab", answer)
        latest = read_audit_log(self.tenant_id, limit=1)[-1]["detail"]
        self.assertNotIn("llama-server", str(latest))
        self.assertNotIn("CUDA", str(latest))

    def test_english_provider_failure_is_clean_and_localized(self):
        data = self._post_with_failing_provider("en")
        answer = data["answer"]
        self.assertEqual(data["language"], "en")
        self.assertIn("The local model is not responding", answer)
        self.assertNotIn("llama-server", answer)
        self.assertNotIn("CUDA", answer)

    def test_russian_provider_failure_is_clean_and_localized(self):
        data = self._post_with_failing_provider("ru")
        answer = data["answer"]
        self.assertEqual(data["language"], "en")
        self.assertIn("Currently I mainly support", answer)
        self.assertNotIn("The local AI model is temporarily unavailable", answer)
        self.assertNotIn("llama-server", answer)
        self.assertNotIn("CUDA", answer)


if __name__ == "__main__":
    unittest.main()
