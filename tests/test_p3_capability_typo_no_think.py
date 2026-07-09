"""P3 — end-to-end: capability typos and lightweight inputs never hit the provider."""
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p3-capability.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient

from backend.app import app
from backend.copilot import conversation_polish, fast_situation_arbiter
from backend.security import create_token, hash_password
from backend.store import create_tenant, create_user, init_db, read_audit_log


CAPABILITY_MATRIX = [
    "nəələr edəbilirsən",
    "nəəələr edə bilərsən",
    "nə edəbilirsən",
    "nə edə bilirsən",
    "nə edə bilərsən",
    "nəynən kömək edə bilərsən",
    "nə bacarırsan",
    "nə bacararsan",
    "nağarabilirsən",
    "neyniyə bilirsən",
    "neler ede bilersen",
    "deyirəm ki nə edəbilirsən",
]


def _headers(username: str, tenant_id: str) -> dict[str, str]:
    init_db()
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    return {"Authorization": f"Bearer {create_token(username, 'viewer', tenant_id)}"}


class CapabilityTypoNoThinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def _post_blocked(self, message: str, tenant_id: str, conversation_id: str | None = None) -> dict:
        headers = _headers(f"{tenant_id}-user", tenant_id)
        with patch("backend.copilot.service.plan_request", new=AsyncMock(side_effect=AssertionError(f"Planner: {message}"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Provider: {message}"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Planner provider: {message}"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Language provider: {message}"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": conversation_id or f"{tenant_id}-conv", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        return payload

    def _assert_clean_capability(self, payload: dict):
        answer = payload["answer"]
        self.assertTrue(answer)
        self.assertIn(payload["intent"], {"capability", "capability_help"})
        self.assertFalse(fast_situation_arbiter.contains_foreign_script(answer), answer)
        self.assertFalse(fast_situation_arbiter.is_truncated(answer), answer)
        for term in conversation_polish.FORBIDDEN_MIXED_TERMS:
            self.assertNotIn(term, answer)
        self.assertEqual(payload["tools_used"], [])

    def test_single_capability_typo_zero_provider(self):
        payload = self._post_blocked("nəələr edəbilirsən", "p3-cap-single")
        self._assert_clean_capability(payload)

    def test_capability_matrix_zero_provider(self):
        for index, message in enumerate(CAPABILITY_MATRIX):
            with self.subTest(message=message):
                payload = self._post_blocked(message, f"p3-cap-{index}")
                self._assert_clean_capability(payload)

    def test_short_lightweight_inputs_zero_provider(self):
        for index, message in enumerate(["salam", "super", "çox ağıllısan", "nəələr edəbilirsən"]):
            with self.subTest(message=message):
                payload = self._post_blocked(message, f"p3-light-{index}")
                self.assertTrue(payload["answer"])
                self.assertFalse(fast_situation_arbiter.contains_foreign_script(payload["answer"]))

    def test_full_p3_transcript(self):
        tenant = "p3-transcript"
        conv = "p3-transcript-conv"
        self._post_blocked("salam", tenant, conv)
        self._post_blocked("necəsən", tenant, conv)
        third = self._post_blocked("nəələr edəbilirsən", tenant, conv)
        self._assert_clean_capability(third)


if __name__ == "__main__":
    unittest.main()
