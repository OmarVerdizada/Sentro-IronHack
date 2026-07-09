from __future__ import annotations

import os
import tempfile
import unittest

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-language-selector.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


def _run(coro):
    import asyncio

    return asyncio.run(coro)


class ChatLanguageSelectorBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "selector-backend"
        cls.username = "selector-user"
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
                "scan_id": "selector-scan",
                "timestamp": "2026-07-02T00:00:00+00:00",
                "source": "local",
                "summary": {"critical": 2, "high": 1, "medium": 1, "low": 0},
                "files": [
                    {"name": "alpha.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 99}},
                    {"name": "beta.yaml", "findings": [{"type": "private_key"}], "risk": {"level": "CRITICAL", "score": 95}},
                    {"name": "gamma.json", "findings": [{"type": "pii"}], "risk": {"level": "MEDIUM", "score": 55}},
                ],
            },
        )
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def test_legacy_selected_language_az_does_not_override_english_message(self):
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "how many critical alerts?", "scan_id": "selector-scan", "selected_language": "az"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["language"], "en")
        self.assertIn("findings", data["answer"].lower())

    def test_legacy_selected_language_en_does_not_override_azerbaijani_message(self):
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "Ne\u00e7\u0259 \u0259d\u0259d medium tap\u0131nt\u0131 var?", "scan_id": "selector-scan", "selected_language": "en"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["language"], "az")

    def test_explicit_selected_language_ru_is_accepted_and_stored_for_ambiguous_input(self):
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "ok", "selected_language": "ru", "selected_language_source": "explicit_user_selection"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["language"], "ru")
        principal = Principal(self.username, "viewer", self.tenant_id)
        session = _run(load_session_context(principal, data["conversation_id"]))
        self.assertEqual(session.get("selected_language"), "ru")
        self.assertEqual(session.get("selected_language_source"), "explicit_user_selection")
        self.assertEqual(session.get("response_language"), "ru")
        self.assertEqual(session.get("language_source"), "ui_selector_explicit")

    def test_session_language_is_used_for_ambiguous_input_when_selector_missing(self):
        first = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "ok", "selected_language": "ru", "selected_language_source": "explicit_user_selection"},
        )
        conv_id = first.json()["conversation_id"]
        second = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "ok", "conversation_id": conv_id},
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["language"], "ru")

    def test_clear_current_language_beats_persisted_explicit_selector(self):
        first = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "ok", "selected_language": "ru", "selected_language_source": "explicit_user_selection"},
        )
        self.assertEqual(first.status_code, 200, first.text)
        conv_id = first.json()["conversation_id"]
        principal = Principal(self.username, "viewer", self.tenant_id)
        session = _run(load_session_context(principal, conv_id))
        self.assertEqual(session.get("selected_language"), "ru")
        self.assertEqual(session.get("response_language"), "ru")
        self.assertEqual(session.get("language_source"), "ui_selector_explicit")

        second = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "what can you do", "conversation_id": conv_id},
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["language"], "en")
        session = _run(load_session_context(principal, conv_id))
        self.assertEqual(session.get("selected_language"), "ru")
        self.assertEqual(session.get("language_source"), "current_turn")
        latest = read_audit_log(self.tenant_id, limit=1)[-1]["detail"]
        self.assertEqual(latest.get("selected_language"), "ru")
        self.assertEqual(latest.get("response_language"), "en")
        self.assertEqual(latest.get("language_source"), "current_turn")

    def test_explicit_language_instruction_beats_russian_selector(self):
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={
                "message": "g\u0259l ingilis dilind\u0259 dan\u0131\u015faq",
                "selected_language": "ru",
                "selected_language_source": "explicit_user_selection",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["language"], "en")
        self.assertIn("English", data["answer"])

    def test_invalid_selected_language_is_rejected(self):
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "hello", "selected_language": "tr"},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
