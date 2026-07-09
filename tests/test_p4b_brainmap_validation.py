from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4b-validation.sqlite")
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


class P4BBrainmapValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        provider_health.reset()

    def _post(self, tenant_id: str, message: str, verbalizer_answer: str) -> dict:
        conversation_id = f"{tenant_id}-{uuid.uuid4().hex[:8]}-conversation"
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value=verbalizer_answer)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={
                    "message": message,
                    "conversation_id": conversation_id,
                    "selected_language": "az",
                    "selected_language_source": "explicit_user_selection",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_assistant_meta_validation_blocks_must_not_content(self):
        payload = self._post(
            "p4b-must-not",
            "niye salam dedikde eyni cavabi verirsen?",
            "Seçilmiş tapıntı üçün say, siyahı və ya müqayisə sualını yazın.",
        )
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "validation_failed", metadata)
        self.assertNotIn("Seçilmiş tapıntı", payload["answer"])
        self.assertNotIn("siyahı və ya müqayisə", payload["answer"])

    def test_validation_blocks_malformed_azerbaijani(self):
        bad = "Uzun müddətli cavablarda bulunmağına görə özümü təsadüfən təqdim edirəm."
        payload = self._post("p4b-bad-az", "cox uzun yazirsan", bad)
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "validation_failed", metadata)
        self.assertNotIn("bulunma", payload["answer"])
        self.assertNotIn("təsadüfən təqdim", payload["answer"])

    def test_fallback_variants_follow_brainmap_subtype(self):
        repeat = self._post(
            "p4b-fallback-repeat",
            "niye eyni cavabi verirsen?",
            "Seçilmiş tapıntı üçün say yazın.",
        )
        long = self._post(
            "p4b-fallback-long",
            "cox uzun yazirsan",
            "Seçilmiş tapıntı üçün say yazın.",
        )
        self.assertNotEqual(repeat["answer"], long["answer"])
        self.assertIn("cavab", repeat["answer"].lower())
        self.assertTrue("qısa" in long["answer"].lower() or "qisa" in long["answer"].lower(), long["answer"])

    def test_provider_final_not_broadened_for_policy_routes(self):
        for index, message in enumerate(["salam", "zorsan", "cox uzun yazirsan", "ne deyirsen anlamadim", "model isleyir?"]):
            with self.subTest(message=message), \
                 patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
                 patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider final called"))), \
                 patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value="Oldu, qısa cavab verəcəyəm.")), \
                 patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
                response = self.client.post(
                    "/api/v1/copilot/chat",
                    headers=_headers(f"p4b-no-final-{index}"),
                    json={
                        "message": message,
                        "conversation_id": f"p4b-no-final-{index}-conversation",
                        "selected_language": "az",
                        "selected_language_source": "explicit_user_selection",
                    },
                )
            self.assertEqual(response.status_code, 200, response.text)
            metadata = response.json().get("metadata") or {}
            self.assertEqual(metadata.get("provider_final_called"), False, metadata)


if __name__ == "__main__":
    unittest.main()
