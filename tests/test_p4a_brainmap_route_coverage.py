from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4a-route-coverage.sqlite")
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
                    "path": f"C:/P4A/medium_{index}.txt",
                    "name": f"medium_{index}.txt",
                    "source": "local",
                    "findings": [{"type": "pii", "risk": "MEDIUM", "description": "Medium finding", "count": 1}],
                    "risk": {"score": 50 + index, "level": "MEDIUM", "reasons": ["PII"]},
                }
                for index in range(1, 3)
            ],
        },
    )


class P4ABrainmapRouteCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post(self, tenant_id: str, message: str) -> dict:
        headers = _headers(tenant_id)
        with patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation", "selected_language": "az"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_model_status_brainmap_is_providerless(self):
        payload = self._post("p4a-model-status", "hal hazırda model işləyir?")
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("brainmap_situation_family"), "MODEL_PROVIDER_STATUS", metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)

    def test_dspm_medium_count_has_evidence_and_metric_policy(self):
        tenant_id = "p4a-medium-count"
        _save_medium_scan(tenant_id)
        payload = self._post(tenant_id, "sistemdə neçə medium alert var?")
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("brainmap_situation_family"), "DSPM_FACTUAL", metadata)
        self.assertEqual(metadata.get("brainmap_situation_subtype"), "severity_count", metadata)
        self.assertEqual(metadata.get("brainmap_evidence_required"), True, metadata)
        self.assertEqual(metadata.get("brainmap_metric_name"), "file_level_finding_count", metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)


if __name__ == "__main__":
    unittest.main()
