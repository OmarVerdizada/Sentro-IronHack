from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-speed-polish.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.az_canned import get_canned_response  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


def _create_tenant_user(tenant_id: str, username: str, role: str = "viewer") -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), role, tenant_id, username)
    except Exception:
        pass


def _auth_headers(username: str, tenant_id: str, role: str = "viewer") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(username, role, tenant_id)}"}


def _save_single_finding_scan(tenant_id: str, scan_id: str, finding_type: str) -> None:
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-06-30T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": 1, "critical": 1, "high": 0, "medium": 0, "low": 0},
            "files": [
                {
                    "path": f"C:/Sensitive/{finding_type}.txt",
                    "name": f"{finding_type}.txt",
                    "source": "local",
                    "findings": [{"type": finding_type, "risk": "CRITICAL", "description": f"{finding_type} detected", "count": 1}],
                    "permissions": {"score": 10, "issues": ["Public link"]},
                    "risk": {
                        "score": 99,
                        "level": "CRITICAL",
                        "reasons": [f"{finding_type} detected"],
                        "remediation": {"actions": ["Rotate or restrict the exposed value"]},
                    },
                }
            ],
        },
    )


class DeterministicSelectedItemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_known_finding_type_explanation_does_not_call_provider(self):
        known_types = [
            "private_key_exposure",
            "jwt_token_exposure",
            "api_key_exposure",
            "password_exposure",
            "pii_exposure",
        ]
        for finding_type in known_types:
            with self.subTest(finding_type=finding_type):
                tenant_id = f"det-template-{finding_type}"
                username = f"user-{finding_type}"
                _create_tenant_user(tenant_id, username)
                _save_single_finding_scan(tenant_id, f"scan-{finding_type}", finding_type)
                headers = _auth_headers(username, tenant_id)

                first = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "show critical findings"})
                self.assertEqual(first.status_code, 200)

                with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError(f"LLM called for {finding_type}"))):
                    second = self.client.post(
                        "/api/v1/copilot/chat",
                        headers=headers,
                        json={"conversation_id": first.json()["conversation_id"], "message": "explain this finding"},
                    )

                self.assertEqual(second.status_code, 200)
                payload = second.json()
                self.assertEqual(payload["tools_used"], ["get_finding_detail"])
                self.assertIn(finding_type, payload["answer"])
                self.assertNotIn("I cannot answer this from available DSPM data", payload["answer"])

    def test_known_finding_type_remediation_does_not_call_provider(self):
        tenant_id = "det-template-remediation"
        username = "det-template-remediation-user"
        _create_tenant_user(tenant_id, username)
        _save_single_finding_scan(tenant_id, "scan-remediation", "api_key_exposure")
        headers = _auth_headers(username, tenant_id)

        first = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "show critical findings"})
        self.assertEqual(first.status_code, 200)

        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("LLM called for remediation"))):
            second = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"conversation_id": first.json()["conversation_id"], "message": "what should I do about this?"},
            )

        self.assertEqual(second.status_code, 200)
        payload = second.json()
        answer = payload["answer"]
        # English follow-up now gets English, type-aware remediation (no provider call).
        self.assertEqual(payload["language"], "en")
        self.assertIn("rotate", answer.lower())
        self.assertIn("api_key_exposure.txt", answer)


class TokenBudgetTests(unittest.TestCase):
    def test_token_budget_mapping(self):
        from backend.copilot.llm_client import get_token_budget

        self.assertEqual(get_token_budget("classification"), 32)
        self.assertEqual(get_token_budget("translation"), 128)
        self.assertEqual(get_token_budget("report_narration"), 512)
        self.assertEqual(get_token_budget("unknown"), 512)

    def test_call_ollama_uses_task_budget(self):
        from backend.copilot import llm_client

        captured_payload = {}

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"message": {"content": "ok"}}

        async def mock_post(*args, **kwargs):
            captured_payload["payload"] = kwargs.get("json", {})
            return FakeResponse()

        with patch.object(llm_client.httpx.AsyncClient, "post", mock_post):
            import asyncio

            asyncio.run(llm_client.call_ollama([{"role": "user", "content": "x"}], task_type="classification"))

        self.assertEqual(captured_payload["payload"]["options"]["num_predict"], 32)


class TimingMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_debug_mode_returns_timings_metadata(self):
        tenant_id = "timing-debug"
        username = "timing-debug-user"
        _create_tenant_user(tenant_id, username)
        headers = _auth_headers(username, tenant_id)

        with patch.dict(os.environ, {"COPILOT_ENABLE_DEBUG_TOOLS": "true"}):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "hello"})

        self.assertEqual(response.status_code, 200)
        metadata = response.json().get("metadata") or {}
        timings = metadata.get("timings") or {}
        self.assertIn("total_ms", timings)
        self.assertEqual(timings.get("route"), "canned")

    def test_audit_contains_elapsed_total_for_canned_route(self):
        tenant_id = "timing-audit"
        username = "timing-audit-user"
        _create_tenant_user(tenant_id, username)
        headers = _auth_headers(username, tenant_id)

        response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "hi"})

        self.assertEqual(response.status_code, 200)
        audit_events = read_audit_log(tenant_id, limit=5)
        self.assertTrue(audit_events)
        latest = audit_events[-1].get("detail") or {}
        self.assertIn("elapsed_ms_total", latest)


class CapabilityHelpTests(unittest.TestCase):
    def test_capability_response_mentions_new_features(self):
        answer = get_canned_response("what can you do", "en", session_id="capability-new-features")

        self.assertIsNotNone(answer)
        self.assertIn("security posture score", answer)
        self.assertIn("compliance frameworks", answer)
        self.assertIn("proactive alerts", answer)

    def test_azerbaijani_capability_response_is_clean_and_complete(self):
        answer = get_canned_response("sən nə edə bilirsən", "az", session_id="capability-az-new-features")

        self.assertIsNotNone(answer)
        self.assertIn("Təhlükəsizlik balınızı", answer)
        self.assertIn("proaktiv xəbərdarlıqlar", answer)
        for bad in ("Ã", "Ä", "Å", "lütfen", "başarılı"):
            self.assertNotIn(bad, answer)


if __name__ == "__main__":
    unittest.main()
