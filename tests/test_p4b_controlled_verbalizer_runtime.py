from __future__ import annotations

import os
import tempfile
import uuid
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4b-runtime.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot import provider_health  # noqa: E402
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


def _save_medium_scan(tenant_id: str) -> None:
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-05T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": 2, "critical": 0, "high": 0, "medium": 2, "low": 0},
            "files": [
                {
                    "path": f"C:/P4B/medium_{index}.txt",
                    "name": f"medium_{index}.txt",
                    "source": "local",
                    "findings": [{"type": "pii", "risk": "MEDIUM", "description": "Medium finding", "count": 1}],
                    "risk": {"score": 50 + index, "level": "MEDIUM", "reasons": ["PII"]},
                }
                for index in range(1, 3)
            ],
        },
    )


class P4BControlledVerbalizerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        provider_health.reset()

    def _post(self, tenant_id: str, message: str, *, conversation_id: str | None = None, verbalizer_answer: str = "Salam, buradayam. Hansı riskə baxaq?") -> dict:
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value=verbalizer_answer)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={
                    "message": message,
                    "conversation_id": conversation_id or f"{tenant_id}-{uuid.uuid4().hex}-conversation",
                    "selected_language": "az",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_controlled_verbalizer_called_for_eligible_social_brainmap(self):
        payload = self._post("p4b-social", "salam", verbalizer_answer="Salam, buradayam. Hansı riskə baxaq?")
        metadata = payload.get("metadata") or {}

        self.assertEqual(payload["answer"], "Salam, buradayam. Hansı riskə baxaq?")
        self.assertEqual(metadata.get("brainmap_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), True, metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), False, metadata)

    def test_factual_count_route_is_not_free_verbalized(self):
        tenant_id = "p4b-count"
        _save_medium_scan(tenant_id)
        payload = self._post(
            tenant_id,
            "sistemde nece medium alert var?",
            verbalizer_answer="Bu cavab sayını dəyişməməlidir.",
        )
        metadata = payload.get("metadata") or {}

        self.assertEqual(metadata.get("brainmap_situation_family"), "DSPM_FACTUAL", metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("brainmap_metric_name"), "file_level_finding_count", metadata)
        self.assertIn("2", payload["answer"])
        self.assertIn("metric=file_level_finding_count", payload["answer"])


if __name__ == "__main__":
    unittest.main()
