from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4a-provider-policy.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot import provider_health  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log  # noqa: E402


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


class P4ABrainmapProviderPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        provider_health.reset()

    def test_provider_is_never_called_for_meta_model_or_social_policy_routes(self):
        messages = [
            "çox uzun yazırsan",
            "nə deyirsən anlamadım",
            "niyə eyni cavabı verirsən?",
            "model işləyir?",
            "salam",
            "zorsan",
        ]
        for index, message in enumerate(messages):
            tenant_id = f"p4a-provider-{index}"
            headers = _headers(tenant_id)
            with self.subTest(message=message), \
                 patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider called"))), \
                 patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
                 patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
                response = self.client.post(
                    "/api/v1/copilot/chat",
                    headers=headers,
                    json={"message": message, "conversation_id": f"{tenant_id}-conversation", "selected_language": "az"},
                )
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            metadata = payload.get("metadata") or {}
            self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
            audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
            self.assertEqual(audit.get("provider_call_count"), 0, audit)


if __name__ == "__main__":
    unittest.main()
