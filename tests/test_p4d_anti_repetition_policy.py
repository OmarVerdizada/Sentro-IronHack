from __future__ import annotations

import asyncio
import os
import tempfile
import time
import unittest
import uuid
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-p4d-antirepetition.sqlite"))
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
def _default_verbalizer_env():
    old = os.environ.get("COPILOT_CONTROLLED_VERBALIZER")
    os.environ.pop("COPILOT_CONTROLLED_VERBALIZER", None)
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("COPILOT_CONTROLLED_VERBALIZER", None)
        else:
            os.environ["COPILOT_CONTROLLED_VERBALIZER"] = old


class P4DAntiRepetitionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        provider_health.reset()

    def tearDown(self) -> None:
        provider_health.reset()

    def test_repeated_greetings_do_not_return_identical_visible_answers(self):
        tenant_id = f"p4d-repeat-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()
        conversation_id = f"{tenant_id}-conversation"
        repeated_provider = AsyncMock(return_value="Salam, buradayam. HansÄ± riskÉ™ baxaq?")
        answers: list[str] = []
        metadata_items: list[dict] = []

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=repeated_provider), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            for _ in range(4):
                response = _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
                answers.append(response.answer)
                metadata_items.append(response.metadata or {})

        self.assertEqual(len(answers), len(set(answers)), answers)
        for answer, metadata in zip(answers, metadata_items):
            self.assertNotIn("SeÃ§ilmiÅŸ tapÄ±ntÄ±", answer)
            self.assertNotIn("Say, siyah", answer)
            self.assertEqual(metadata.get("anti_repetition_applied"), True, metadata)
            self.assertGreaterEqual(int(metadata.get("recent_fingerprint_count") or 0), 0, metadata)
            self.assertTrue(metadata.get("response_variant_seed"), metadata)

    def test_provider_unhealthy_fallback_variants_also_vary(self):
        tenant_id = f"p4d-unhealthy-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        conversation_id = f"{tenant_id}-conversation"
        provider_health.record_failure("OLLAMA_ERROR", "HTTP 500: llama-server process has terminated")
        answers: list[str] = []

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=AssertionError("controlled verbalizer called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            for _ in range(3):
                response = _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
                answers.append(response.answer)
                metadata = response.metadata or {}
                self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
                self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), True, metadata)
                self.assertEqual(metadata.get("controlled_verbalizer_fallback_reason"), "provider_unhealthy", metadata)

        self.assertEqual(len(answers), len(set(answers)), answers)

    def test_repeated_answer_complaint_variants_are_not_identical(self):
        tenant_id = f"p4d-meta-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()
        conversation_id = f"{tenant_id}-conversation"
        answers: list[str] = []

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value="DÃ¼z deyirsÉ™n, eyni cavab tÉ™krarlanmamalÄ± idi.")), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
            _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
            for _ in range(2):
                response = _run(handle_chat("niyÉ™ eyni cavab verirsÉ™n?", principal, conversation_id, None, selected_language="az"))
                answers.append(response.answer)
                metadata = response.metadata or {}
                self.assertEqual(metadata.get("brainmap_situation_family"), "ASSISTANT_BEHAVIOR_META", metadata)
                self.assertEqual(metadata.get("brainmap_situation_subtype"), "repeated_answer_complaint", metadata)
                self.assertEqual(metadata.get("provider_final_called"), False, metadata)

        self.assertEqual(len(answers), len(set(answers)), answers)
        self.assertTrue(all("cavab" in answer.lower() for answer in answers), answers)

    def test_short_style_preference_limits_next_social_verbalizer_answer(self):
        tenant_id = f"p4d-short-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()
        conversation_id = f"{tenant_id}-conversation"

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=["Oldu, qÄ±sa saxlayacaÄŸam.", "Salam, buradayam."])), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("Ã§ox uzun yazÄ±rsan", principal, conversation_id, None, selected_language="az"))
            response = _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))

        metadata = response.metadata or {}
        self.assertEqual(metadata.get("brainmap_preferred_verbosity"), "short", metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_preferred_verbosity"), "short", metadata)
        self.assertLessEqual(len(response.answer.split()), 8, response.answer)

    def test_similarity_retry_uses_second_response_inside_timeout_budget(self):
        tenant_id = f"p4d-retry-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        provider_health.record_success()
        conversation_id = f"{tenant_id}-conversation"
        outputs = [
            "Salam, buradayam. HansÄ± riskÉ™ baxaq?",
            "Salam, buradayam. HansÄ± riskÉ™ baxaq?",
            "Buradayam. HansÄ± scan vÉ™ ya riskÉ™ baxaq?",
        ]

        started = time.perf_counter()
        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=outputs)), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
            response = _run(handle_chat("salam", principal, conversation_id, None, selected_language="az"))
        elapsed = time.perf_counter() - started

        metadata = response.metadata or {}
        self.assertIn("Buradayam", response.answer)
        self.assertNotEqual(response.answer, "Salam, buradayam. HansÄ± riskÉ™ baxaq?")
        self.assertEqual(metadata.get("controlled_verbalizer_similarity_retry_used"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_similarity_blocked"), False, metadata)
        self.assertLess(elapsed, 3.0)


if __name__ == "__main__":
    unittest.main()
