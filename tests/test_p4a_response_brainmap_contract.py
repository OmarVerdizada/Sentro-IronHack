from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4a-contract.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, save_scan_history  # noqa: E402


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
            "path": f"C:/P4A/medium_{index}.txt",
            "name": f"medium_{index}.txt",
            "source": "local",
            "findings": [{"type": "pii", "risk": "MEDIUM", "description": "Medium finding", "count": 1}],
            "risk": {"score": 45 + index, "level": "MEDIUM", "reasons": ["PII"], "remediation": {"actions": ["Review access"]}},
        }
        for index in range(1, 4)
    ]
    files.append(
        {
            "path": "C:/P4A/critical_secret.txt",
            "name": "critical_secret.txt",
            "source": "local",
            "findings": [{"type": "api_key", "risk": "CRITICAL", "description": "Credential finding", "count": 1}],
            "risk": {"score": 96, "level": "CRITICAL", "reasons": ["Credential"], "remediation": {"actions": ["Rotate key"]}},
        }
    )
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-05T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 1, "high": 0, "medium": 3, "low": 0},
            "files": files,
        },
    )


class P4AResponseBrainmapContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post(self, tenant_id: str, message: str, *, conversation_id: str | None = None) -> dict:
        headers = _headers(tenant_id)
        with patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={
                    "message": message,
                    "conversation_id": conversation_id or f"{tenant_id}-conversation",
                    "selected_language": "az",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def assert_brainmap_metadata(self, payload: dict) -> dict:
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("brainmap_used"), True, metadata)
        self.assertTrue(metadata.get("brainmap_id"), metadata)
        self.assertTrue(metadata.get("brainmap_situation_family"), metadata)
        self.assertTrue(metadata.get("brainmap_situation_subtype"), metadata)
        self.assertIn("brainmap_provider_final_allowed", metadata)
        self.assertEqual(metadata.get("brainmap_fallback_after_ms"), 3000, metadata)
        return metadata

    def test_representative_routes_attach_brainmap_metadata(self):
        tenant_id = "p4a-coverage"
        _save_scan(tenant_id)
        conversation_id = f"{tenant_id}-conversation"
        cases = [
            "salam",
            "necəsən",
            "zorsan",
            "nəələr edəbilirsən",
            "model işləyir?",
            "sistemdə neçə medium alert var?",
            "yeni skan et",
            "nə dəyişib?",
            "ilk nəyi düzəldim?",
            "çox uzun yazırsan",
            "nə?",
        ]
        for message in cases:
            with self.subTest(message=message):
                payload = self._post(tenant_id, message, conversation_id=conversation_id)
                self.assert_brainmap_metadata(payload)

    def test_assistant_behavior_meta_policy_for_too_long_feedback(self):
        payload = self._post("p4a-too-long", "çox uzun yazırsan")
        metadata = self.assert_brainmap_metadata(payload)
        self.assertEqual(metadata.get("brainmap_situation_family"), "ASSISTANT_BEHAVIOR_META", metadata)
        self.assertIn(metadata.get("brainmap_situation_subtype"), {"response_too_long_feedback", "style_preference_update"}, metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
        self.assertEqual(metadata.get("brainmap_selected_finding_allowed"), False, metadata)

    def test_repeated_answer_complaint_policy_requires_variation(self):
        payload = self._post("p4a-repeat-complaint", "niyə salam dedikdə eyni cavabı verirsən?")
        metadata = self.assert_brainmap_metadata(payload)
        self.assertEqual(metadata.get("brainmap_situation_family"), "ASSISTANT_BEHAVIOR_META", metadata)
        self.assertEqual(metadata.get("brainmap_situation_subtype"), "repeated_answer_complaint", metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
        self.assertEqual(metadata.get("brainmap_variation_required"), True, metadata)

    def test_unknown_short_input_after_previous_answer_gets_previous_answer_policy(self):
        tenant_id = "p4a-short-prev"
        conversation_id = f"{tenant_id}-conversation"
        self._post(tenant_id, "salam", conversation_id=conversation_id)
        payload = self._post(tenant_id, "nə?", conversation_id=conversation_id)
        metadata = self.assert_brainmap_metadata(payload)
        self.assertIn(metadata.get("brainmap_situation_family"), {"ASSISTANT_BEHAVIOR_META", "AMBIGUOUS_OR_UNKNOWN"}, metadata)
        self.assertIn(metadata.get("brainmap_situation_subtype"), {"clarify_previous_response", "clarification_required"}, metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
        self.assertTrue(metadata.get("brainmap_previous_answer_allowed") or metadata.get("brainmap_ai_arbiter_required"), metadata)


if __name__ == "__main__":
    unittest.main()
