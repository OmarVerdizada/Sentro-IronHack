"""Provider health circuit breaker — unit + no-spam behaviour."""
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-circuit.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from backend.copilot import provider_health as ph


CRASH_MSG = "HTTP 500: llama-server process has terminated: CUDA error: shared object initialization failed"


class CircuitBreakerTests(unittest.TestCase):
    def setUp(self):
        ph.reset()

    def tearDown(self):
        ph.reset()

    def test_crash_opens_circuit(self):
        opened = ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        self.assertTrue(opened)
        snap = ph.snapshot()
        self.assertEqual(snap["provider_health_status"], "unhealthy")
        self.assertTrue(snap["provider_circuit_open"])
        self.assertGreaterEqual(snap["provider_failure_count"], 1)
        self.assertEqual(snap["provider_last_error_type"], "ollama_cuda_or_server_crash")

    def test_open_circuit_blocks_calls(self):
        ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        allowed, reason = ph.allow_provider_call()
        self.assertFalse(allowed)
        self.assertEqual(reason, "circuit_open")

    def test_success_closes_circuit(self):
        ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        ph.record_success()
        snap = ph.snapshot()
        self.assertEqual(snap["provider_health_status"], "healthy")
        self.assertFalse(snap["provider_circuit_open"])
        allowed, _ = ph.allow_provider_call()
        self.assertTrue(allowed)

    def test_half_open_after_cooldown(self):
        ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        # Force cooldown elapsed.
        ph._state.cooldown_until = ph._now() - 1  # type: ignore[attr-defined]
        allowed, reason = ph.allow_provider_call()
        self.assertTrue(allowed)
        self.assertEqual(reason, "half_open_probe")
        self.assertEqual(ph._state.circuit_state, "half_open")  # type: ignore[attr-defined]

    def test_non_crash_error_does_not_open(self):
        opened = ph.record_failure("OLLAMA_INVALID_RESPONSE", "Ollama returned an invalid response.")
        self.assertFalse(opened)
        self.assertFalse(ph.snapshot()["provider_circuit_open"])

    def test_error_classification(self):
        self.assertEqual(ph.classify_error("OLLAMA_ERROR", CRASH_MSG), "ollama_cuda_or_server_crash")
        self.assertEqual(ph.classify_error("OLLAMA_TIMEOUT", "ollama timeout after 35s"), "ollama_timeout")
        self.assertEqual(ph.classify_error("OLLAMA_UNREACHABLE", "connection refused"), "ollama_unreachable")

    def test_safe_message_redacts_secrets(self):
        ph.record_failure("OLLAMA_ERROR", "HTTP 500 api_key=SECRETVALUE123 terminated")
        snap = ph.snapshot()
        self.assertNotIn("SECRETVALUE123", snap["provider_last_error_message_safe"])


from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log  # noqa: E402


def _headers(tenant_id: str) -> dict[str, str]:
    init_db()
    for fn in (lambda: create_tenant(tenant_id, tenant_id), lambda: create_user(f"{tenant_id}-u", hash_password("Password123"), "viewer", tenant_id, f"{tenant_id}-u")):
        try:
            fn()
        except Exception:
            pass
    return {"Authorization": f"Bearer {create_token(f'{tenant_id}-u', 'viewer', tenant_id)}"}


class CircuitBreakerServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def tearDown(self):
        ph.reset()

    def test_provider_dependent_request_skips_provider(self):
        ph.reset()
        ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers("cb-skip"),
                json={"message": "mənə ümumi izah ver", "conversation_id": "cb-skip-conv", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["task_type"], "provider_unavailable")
        self.assertIn("cavab vermir", payload["answer"].lower())
        audit = read_audit_log("cb-skip", limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertEqual(audit.get("provider_skip_reason"), "circuit_open")
        self.assertTrue(audit.get("provider_circuit_open"))

    def test_no_provider_spam_during_cooldown(self):
        ph.reset()
        ph.record_failure("OLLAMA_ERROR", CRASH_MSG)
        provider_mock = AsyncMock(side_effect=AssertionError("provider called during cooldown"))
        planner_mock = AsyncMock(side_effect=AssertionError("planner called during cooldown"))
        with patch("backend.copilot.service.call_ollama", new=provider_mock), \
             patch("backend.copilot.planner.call_ollama", new=planner_mock):
            for i in range(3):
                response = self.client.post(
                    "/api/v1/copilot/chat",
                    headers=_headers("cb-spam"),
                    json={"message": f"mənə ümumi izah ver {i}", "conversation_id": "cb-spam-conv", "selected_language": "az"},
                )
                self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(provider_mock.call_count, 0)
        self.assertEqual(planner_mock.call_count, 0)


if __name__ == "__main__":
    unittest.main()
