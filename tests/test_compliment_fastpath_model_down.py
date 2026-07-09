"""Compliment fastpath (zero-provider) + deterministic routes survive model-down."""
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-compliment.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient

from backend.app import app
from backend.copilot import provider_health
from backend.security import create_token, hash_password
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history


CRASH_MSG = "HTTP 500: llama-server process has terminated: CUDA error: shared object initialization failed"

COMPLIMENTS = [
    "zorsan", "supersən", "əlasan", "bravo", "super", "çox ağıllısan",
    "bomba kimisən", "möhtəşəmsən", "mükəmməlsən", "mükəmməl", "çox yaxşısan",
    "great", "nice", "good job",
]


def _headers(tenant_id: str) -> dict[str, str]:
    init_db()
    for fn in (lambda: create_tenant(tenant_id, tenant_id), lambda: create_user(f"{tenant_id}-u", hash_password("Password123"), "viewer", tenant_id, f"{tenant_id}-u")):
        try:
            fn()
        except Exception:
            pass
    return {"Authorization": f"Bearer {create_token(f'{tenant_id}-u', 'viewer', tenant_id)}"}


def _seed_scan(tenant_id: str):
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "files": [
                {"name": "a.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 95}},
                {"name": "b.doc", "findings": [{"type": "email"}], "risk": {"level": "MEDIUM", "score": 45}},
                {"name": "c.doc", "findings": [{"type": "phone_number"}], "risk": {"level": "MEDIUM", "score": 42}},
            ],
        },
    )


class ComplimentFastpathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def tearDown(self):
        provider_health.reset()

    def _post_no_provider(self, message: str, tenant_id: str, conv: str | None = None):
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={"message": message, "conversation_id": conv or f"{tenant_id}-conv", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        return payload

    def test_zorsan_zero_provider(self):
        provider_health.reset()  # healthy
        payload = self._post_no_provider("zorsan", "cmp-zorsan")
        self.assertEqual(payload["task_type"], "small_talk")
        self.assertTrue(payload["answer"])
        self.assertNotIn("cavab vermir", payload["answer"].lower())  # not the model-down text

    def test_compliment_matrix_zero_provider(self):
        for index, message in enumerate(COMPLIMENTS):
            with self.subTest(message=message):
                payload = self._post_no_provider(message, f"cmp-{index}")
                self.assertEqual(payload["task_type"], "small_talk")
                self.assertTrue(payload["answer"])

    def test_compliment_zero_provider_even_when_model_down(self):
        provider_health.reset()
        provider_health.record_failure("OLLAMA_ERROR", CRASH_MSG)
        payload = self._post_no_provider("zorsan", "cmp-down")
        self.assertEqual(payload["task_type"], "small_talk")
        self.assertNotIn("cavab vermir", payload["answer"].lower())

    def test_structured_routes_survive_model_down(self):
        tenant = "cmp-structured"
        _seed_scan(tenant)
        provider_health.reset()
        provider_health.record_failure("OLLAMA_ERROR", CRASH_MSG)
        payload = self._post_no_provider("sistemdə neçə medium alert var?", tenant)
        # Deterministic count route answered, not the provider-down fallback.
        self.assertNotIn("sərbəst sualı generasiya edə bilmirəm", payload["answer"])
        self.assertNotEqual(payload["task_type"], "provider_unavailable")


if __name__ == "__main__":
    unittest.main()
