import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-zero-provider.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient

from backend.app import app
from backend.security import create_token, hash_password
from backend.store import create_tenant, create_user, init_db, read_audit_log


def _token(username: str, tenant_id: str) -> str:
    return create_token(username, "viewer", tenant_id)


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
    return {"Authorization": f"Bearer {_token(username, tenant_id)}"}


class ZeroProviderSmallTalkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def _post_with_all_providers_blocked(self, message: str, tenant_id: str) -> dict:
        headers = _headers(f"{tenant_id}-user", tenant_id)
        with patch("backend.copilot.service.plan_request", new=AsyncMock(side_effect=AssertionError(f"Planner called for: {message}"))), \
             patch("backend.copilot.service.execute_tools", new=AsyncMock(side_effect=AssertionError(f"Tools called for: {message}"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Service provider called for: {message}"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Planner provider called for: {message}"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError(f"Language provider called for: {message}"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        return payload

    def test_small_talk_zero_provider_calls(self):
        az_e = chr(0x0259)
        az_o = chr(0x00F6)
        az_u = chr(0x00FC)
        small_talk_messages = [
            "salam",
            f"nec{az_e}s{az_e}n",
            "necesen",
            f"Nec{az_e}s{az_e}n?",
            "NECESEN",
            f"{az_o}z{az_u}n nec{az_e}s{az_e}n",
            "ozun necesen",
            f"n{az_e} var n{az_e} yox",
            f"n{az_e} x{az_e}b{az_e}r",
            f"salam nec{az_e}s{az_e}n",
            "how are you",
            "hello",
            "hi",
            "hey",
            "thanks",
            "tesekkurler",
        ]
        for index, message in enumerate(small_talk_messages):
            with self.subTest(message=message):
                payload = self._post_with_all_providers_blocked(message, f"zero-small-talk-{index}")
                self.assertIn(payload["intent"], {"small_talk", "capability_help"})
                self.assertEqual(payload["tools_used"], [])
                self.assertTrue(payload["answer"])

    def test_unsupported_language_zero_provider(self):
        unsupported_messages = [
            "".join(chr(code) for code in (0x043F, 0x0440, 0x0438, 0x0432, 0x0435, 0x0442)),
            "".join(chr(code) for code in (0x043A, 0x0430, 0x043A, 0x0020, 0x0434, 0x0435, 0x043B, 0x0430)),
            "".join(chr(code) for code in (0x3053, 0x3093, 0x306B, 0x3061, 0x306F)),
            "".join(chr(code) for code in (0x0645, 0x0631, 0x062D, 0x0628, 0x0627)),
        ]
        for index, message in enumerate(unsupported_messages):
            with self.subTest(message=message):
                payload = self._post_with_all_providers_blocked(message, f"zero-unsupported-{index}")
                self.assertEqual(payload["intent"], "unclear")
                self.assertEqual(payload["task_type"], "unsupported_language")
                self.assertEqual(payload["tools_used"], [])
                answer_lower = payload["answer"].lower()
                self.assertTrue(
                    "az" in answer_lower and ("ngilis" in answer_lower or "english" in answer_lower),
                    payload["answer"],
                )


if __name__ == "__main__":
    unittest.main()
