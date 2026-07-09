"""Model status route is deterministic and zero-provider."""
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-model-status.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient

from backend.app import app
from backend.copilot import provider_health
from backend.security import create_token, hash_password
from backend.store import create_tenant, create_user, init_db, read_audit_log


CRASH_MSG = "HTTP 500: llama-server process has terminated: CUDA error: shared object initialization failed"


def _headers(tenant_id: str) -> dict[str, str]:
    init_db()
    for fn in (lambda: create_tenant(tenant_id, tenant_id), lambda: create_user(f"{tenant_id}-u", hash_password("Password123"), "viewer", tenant_id, f"{tenant_id}-u")):
        try:
            fn()
        except Exception:
            pass
    return {"Authorization": f"Bearer {create_token(f'{tenant_id}-u', 'viewer', tenant_id)}"}


class ModelStatusRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def tearDown(self):
        provider_health.reset()

    def _post_no_provider(self, message: str, tenant_id: str) -> dict:
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner called"))), \
             patch("backend.copilot.service.check_ollama_model_health", new=AsyncMock(side_effect=AssertionError("health HTTP called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={"message": message, "conversation_id": f"{tenant_id}-conv", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_final_called"))
        self.assertFalse(audit.get("provider_planning_called"))
        return payload, audit

    def test_model_status_when_circuit_open(self):
        provider_health.reset()
        provider_health.record_failure("OLLAMA_ERROR", CRASH_MSG)
        payload, audit = self._post_no_provider("model hazırda işləmir?", "ms-open")
        self.assertEqual(payload["task_type"], "model_status")
        self.assertIn("cavab vermir", payload["answer"].lower())
        self.assertIn("dashboard", payload["answer"].lower())
        self.assertTrue(audit.get("provider_circuit_open"))
        self.assertEqual(audit.get("provider_health_status"), "unhealthy")

    def test_model_status_variants_open(self):
        provider_health.reset()
        provider_health.record_failure("OLLAMA_ERROR", CRASH_MSG)
        for index, message in enumerate(["model işləmir?", "model niyə cavab vermir?", "ollama status", "provider status", "AI model down?"]):
            with self.subTest(message=message):
                payload, _ = self._post_no_provider(message, f"ms-var-{index}")
                self.assertEqual(payload["task_type"], "model_status")

    def test_model_status_when_healthy_no_false_crash(self):
        provider_health.reset()  # clean state → no recorded error
        payload, audit = self._post_no_provider("model status", "ms-clean")
        self.assertEqual(payload["task_type"], "model_status")
        self.assertNotIn("cavab vermir", payload["answer"].lower())
        self.assertIn("no critical provider error", payload["answer"].lower())
        self.assertFalse(audit.get("provider_circuit_open"))


if __name__ == "__main__":
    unittest.main()
