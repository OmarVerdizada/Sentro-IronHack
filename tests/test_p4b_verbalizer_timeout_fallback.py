from __future__ import annotations

import asyncio
import os
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4b-timeout.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot import provider_health  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db  # noqa: E402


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


class P4BVerbalizerTimeoutFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def tearDown(self) -> None:
        provider_health.reset()

    def test_timeout_uses_brainmap_fallback_quickly(self):
        async def slow_provider(*_args, **_kwargs):
            await asyncio.sleep(0.2)
            return "Salam, gecikmiş cavab."

        started = time.perf_counter()
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1", "COPILOT_CONTROLLED_VERBALIZER_TIMEOUT_MS": "50"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=slow_provider)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers("p4b-timeout"),
                json={"message": "salam", "conversation_id": "p4b-timeout-conversation", "selected_language": "az"},
            )
        elapsed = time.perf_counter() - started
        self.assertEqual(response.status_code, 200, response.text)
        self.assertLess(elapsed, 1.0)
        payload = response.json()
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "timeout", metadata)
        self.assertTrue(payload["answer"])

    def test_provider_unhealthy_skips_verbalizer(self):
        provider_health.record_failure("OLLAMA_ERROR", "HTTP 500: llama-server process has terminated")
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=AssertionError("controlled verbalizer provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers("p4b-unhealthy"),
                json={"message": "zorsan", "conversation_id": "p4b-unhealthy-conversation", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "provider_unhealthy", metadata)
        self.assertNotIn("model", payload["answer"].lower())


if __name__ == "__main__":
    unittest.main()
