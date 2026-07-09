from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-prompt4-fastpaths.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history  # noqa: E402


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


def _save_scan(tenant_id: str) -> None:
    files = [
        {
            "path": f"C:/Prompt4/critical_{index}.txt",
            "name": f"critical_{index}.txt",
            "source": "local",
            "findings": [{"type": "secret", "risk": "CRITICAL", "description": "Critical finding", "count": 1}],
            "risk": {"score": 90 + index, "level": "CRITICAL", "reasons": ["Secret"], "remediation": {"actions": ["Rotate"]}},
        }
        for index in range(1, 5)
    ]
    files.extend(
        {
            "path": f"C:/Prompt4/medium_{index}.txt",
            "name": f"medium_{index}.txt",
            "source": "local",
            "findings": [{"type": "pii", "risk": "MEDIUM", "description": "Medium finding", "count": 1}],
            "risk": {"score": 50 + index, "level": "MEDIUM", "reasons": ["PII"], "remediation": {"actions": ["Review"]}},
        }
        for index in range(1, 4)
    )
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 4, "high": 0, "medium": 3, "low": 0},
            "files": files,
        },
    )


class AiPlannerFastPathPreservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_with_planner_forbidden(self, tenant_id: str, message: str, *, save_scan: bool = False) -> tuple[dict, dict]:
        headers = _headers(tenant_id)
        if save_scan:
            _save_scan(tenant_id)
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        return response.json(), audit

    def test_deterministic_greeting_does_not_call_planner(self):
        payload, _audit = self._post_with_planner_forbidden("prompt4-salam", "salam")
        self.assertIn("Salam", payload["answer"])

    def test_deterministic_status_does_not_call_planner(self):
        payload, _audit = self._post_with_planner_forbidden("prompt4-status", "necəsən")
        self.assertIn("Yaxşıyam", payload["answer"])

    def test_arithmetic_does_not_call_planner(self):
        payload, _audit = self._post_with_planner_forbidden("prompt4-math", "5+5")
        self.assertEqual(payload["answer"].strip(), "10")

    def test_clear_count_does_not_call_planner(self):
        payload, _audit = self._post_with_planner_forbidden(
            "prompt4-count",
            "neçə ədəd medium tapıntı var?",
            save_scan=True,
        )
        self.assertEqual(payload["task_type"], "severity_count")
        self.assertIn("3", payload["answer"])

    def test_clear_list_does_not_call_planner(self):
        payload, _audit = self._post_with_planner_forbidden(
            "prompt4-list",
            "show 3 critical findings",
            save_scan=True,
        )
        self.assertEqual(payload["task_type"], "critical_findings_list")
        self.assertLessEqual(payload["answer"].count(".txt"), 3)

    def test_compound_random_remediation_is_deterministic_no_provider(self):
        tenant_id = "prompt4-compound"
        headers = _headers(tenant_id)
        _save_scan(tenant_id)
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={
                    "message": "random critical alert çıxart və nələr etməliyəm step by step başa sal",
                    "conversation_id": f"{tenant_id}-conversation",
                    "selected_language": "az",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(payload["task_type"], "list_plus_remediation")
        self.assertLessEqual(payload["answer"].count(".txt"), 1)
        self.assertFalse(audit.get("planner_used"), audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertEqual(audit.get("planner_intent"), "critical_findings")
        self.assertEqual(audit.get("selection_mode"), "random")
        self.assertTrue(audit.get("needs_step_by_step"), audit)


if __name__ == "__main__":
    unittest.main()
