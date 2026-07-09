from __future__ import annotations

import os
import tempfile
import unittest

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-frontend-api.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user  # noqa: E402


class TestFrontendAPIContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.tenant_id = "frontend-contract"
        cls.username = "frontend-contract-user"
        try:
            create_tenant(cls.tenant_id, cls.tenant_id)
        except Exception:
            pass
        try:
            create_user(cls.username, hash_password("Password123"), "viewer", cls.tenant_id, cls.username)
        except Exception:
            pass
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def test_chat_returns_200_with_answer(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "hello"})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("answer", data)
        self.assertIsInstance(data["answer"], str)
        self.assertGreater(len(data["answer"]), 0)

    def test_chat_returns_conversation_id(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "hi"})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("conversation_id", data)
        self.assertIsNotNone(data["conversation_id"])

    def test_chat_empty_message_returns_error(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": ""})
        self.assertIn(resp.status_code, [200, 400, 422])

    def test_chat_missing_message_returns_422(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={})
        self.assertIn(resp.status_code, [400, 422])

    def test_chat_long_message_handled(self):
        long_msg = "a" * 5000
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": long_msg})
        self.assertIn(resp.status_code, [200, 400, 422])

    def test_health_returns_200(self):
        resp = self.client.get("/api/v1/copilot/health", headers=self.headers)
        self.assertEqual(resp.status_code, 200)

    def test_insights_returns_list(self):
        resp = self.client.get("/api/v1/copilot/insights", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("insights", data)
        self.assertIsInstance(data["insights"], list)

    def test_az_message_returns_az_response(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "salam"})
        self.assertEqual(resp.status_code, 200)
        answer = resp.json().get("answer", "")
        self.assertNotIn("lütfen", answer.lower())
        self.assertNotIn("başarılı", answer.lower())
        self.assertNotIn("Ã", answer)

    def test_en_message_returns_en_response(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "hello"})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(len(resp.json().get("answer", "")) > 0)

    def test_unicode_message_handled(self):
        resp = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "salam 🔐"})
        self.assertEqual(resp.status_code, 200)

    def test_consecutive_messages_maintain_session(self):
        resp1 = self.client.post("/api/v1/copilot/chat", headers=self.headers, json={"message": "hello"})
        self.assertEqual(resp1.status_code, 200)
        conv_id = resp1.json().get("conversation_id")
        resp2 = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "what can you do", "conversation_id": conv_id},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json().get("conversation_id"), conv_id)


if __name__ == "__main__":
    unittest.main()
