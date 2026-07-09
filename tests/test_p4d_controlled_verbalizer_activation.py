from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-p4d-activation.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot import provider_health  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str) -> Principal:
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


@contextmanager
def _controlled_verbalizer_env(value: str | None):
    old = os.environ.get("COPILOT_CONTROLLED_VERBALIZER")
    if value is None:
        os.environ.pop("COPILOT_CONTROLLED_VERBALIZER", None)
    else:
        os.environ["COPILOT_CONTROLLED_VERBALIZER"] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("COPILOT_CONTROLLED_VERBALIZER", None)
        else:
            os.environ["COPILOT_CONTROLLED_VERBALIZER"] = old


class P4DControlledVerbalizerActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        provider_health.reset()

    def tearDown(self) -> None:
        provider_health.reset()

    def test_greeting_uses_controlled_verbalizer_by_default_when_provider_is_healthy(self):
        tenant_id = f"p4d-default-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()
        verbalizer_answer = "Salam! Son scan uzre esas risklerden baslayaq."

        with _controlled_verbalizer_env(None), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value=verbalizer_answer)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("salam", principal, f"{tenant_id}-conversation", None, selected_language="az"))

        metadata = response.metadata or {}
        self.assertEqual(response.answer, verbalizer_answer)
        self.assertEqual(metadata.get("brainmap_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_default_enabled"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_result"), "success", metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)

    def test_env_zero_disables_provider_backed_verbalizer_and_uses_local_variant(self):
        tenant_id = f"p4d-disabled-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()

        with _controlled_verbalizer_env("0"), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=AssertionError("controlled verbalizer called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("salam", principal, f"{tenant_id}-conversation", None, selected_language="az"))

        metadata = response.metadata or {}
        self.assertEqual(metadata.get("controlled_verbalizer_default_enabled"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_disabled_by_config"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "disabled_by_config", metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertTrue(response.answer)

    def test_validation_blocks_invented_dspm_numbers_from_non_evidence_verbalizer(self):
        tenant_id = f"p4d-invented-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()

        with _controlled_verbalizer_env(None), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value="SistemdÉ™ 999 kritik tapÄ±ntÄ± var.")), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("salam", principal, f"{tenant_id}-conversation", None, selected_language="az"))

        metadata = response.metadata or {}
        self.assertEqual(metadata.get("controlled_verbalizer_validation_failed"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "validation_failed", metadata)
        self.assertNotIn("999", response.answer)


if __name__ == "__main__":
    unittest.main()
