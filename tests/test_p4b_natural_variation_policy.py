from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-p4b-variation.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot import provider_health, session_context  # noqa: E402
from backend.security import Principal, create_token, hash_password  # noqa: E402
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


class P4BNaturalVariationPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        provider_health.reset()
        self.client = TestClient(app)

    async def test_repeated_greetings_are_not_all_identical_and_fingerprints_are_stored(self):
        tenant_id = f"p4b-variation-{uuid.uuid4().hex[:8]}"
        conversation_id = f"{tenant_id}-conversation"
        answers: list[str] = []
        provider_outputs = [
            "Salam, buradayam. Hansı riskə baxaq?",
            "Salam! Son scan üzrə nəyə baxaq?",
            "Buyur, DSPM riskləri üzrə buradayam.",
        ]

        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=provider_outputs)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            for _ in range(3):
                response = self.client.post(
                    "/api/v1/copilot/chat",
                    headers=_headers(tenant_id),
                    json={"message": "salam", "conversation_id": conversation_id, "selected_language": "az"},
                )
                self.assertEqual(response.status_code, 200, response.text)
                payload = response.json()
                answers.append(payload["answer"])
                metadata = payload.get("metadata") or {}
                self.assertEqual(metadata.get("brainmap_variation_required"), True, metadata)
                self.assertEqual(metadata.get("controlled_verbalizer_fingerprint_saved"), True, metadata)
                self.assertNotIn("Say, siyah", payload["answer"])

        self.assertGreater(len(set(answers)), 1, answers)
        state = await session_context.load_session_context(
            Principal(tenant_id=tenant_id, subject=f"{tenant_id}-viewer", role="viewer"),
            conversation_id,
        )
        self.assertTrue((state or {}).get("recent_response_fingerprints"), state)
        self.assertTrue((state or {}).get("recent_brainmap_response_fingerprints"), state)

    def test_short_style_preference_affects_next_verbalizer_budget(self):
        provider_health.reset()
        tenant_id = f"p4b-short-style-{uuid.uuid4().hex[:8]}"
        conversation_id = f"{tenant_id}-conversation"
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value="Oldu, qısa saxlayacağam.")), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            first = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={"message": "cox uzun yazirsan", "conversation_id": conversation_id, "selected_language": "az"},
            )
            self.assertEqual(first.status_code, 200, first.text)
            second = self.client.post(
                "/api/v1/copilot/chat",
                headers=_headers(tenant_id),
                json={"message": "salam", "conversation_id": conversation_id, "selected_language": "az"},
            )
        self.assertEqual(second.status_code, 200, second.text)
        payload = second.json()
        metadata = payload.get("metadata") or {}
        self.assertEqual(metadata.get("brainmap_preferred_verbosity"), "short", metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_preferred_verbosity"), "short", metadata)
        self.assertLessEqual(len(payload["answer"].split()), 8, payload["answer"])


if __name__ == "__main__":
    unittest.main()
