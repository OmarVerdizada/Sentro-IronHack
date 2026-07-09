"""English-first AI reachability tests.

The Copilot must default to English, answer in the current message's language,
reach the controlled verbalizer for safe natural routes when the provider is
healthy, and fall back to *English* (never Azerbaijani) for English input.

Requests do not send `selected_language` — this mirrors the fixed frontend,
which no longer ships a hardcoded Azerbaijani default and lets the backend
detect the language of each message.
"""
from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot import provider_health
from backend.copilot.service import handle_chat
from backend.security import Principal

_AZ_CANNED = (
    "Salam", "Yenə Salam", "buradayam", "hazıram", "İstəsən",
    "Dəstəklənir", "Dəstəklənmir", "tapıntı", "nə edə",
    "Cavabı Azərbaycan dilində", "təhlükəsiz şəkildə davam",
)


def _run(coro):
    return asyncio.run(coro)


def _assert_no_az_leak(test, answer):
    for fragment in _AZ_CANNED:
        test.assertNotIn(fragment, answer or "", f"Azerbaijani fragment leaked: {fragment!r}")


class EnglishFirstAiReachability(unittest.TestCase):
    def setUp(self):
        provider_health.reset()
        self._n = 0

    def tearDown(self):
        # Never leak circuit-breaker state into other tests in full discovery.
        provider_health.reset()

    def _principal(self):
        self._n += 1
        return Principal(f"enf-user-{id(self)}-{self._n}", "viewer", f"enf-tenant-{id(self)}-{self._n}")

    def _chat(self, message, conv, principal, healthy=False):
        """Drive one turn. When healthy=True the provider is mocked to return a
        natural answer so the controlled verbalizer is exercised."""
        if healthy:
            # Prime the circuit breaker to healthy and mock the model the
            # controlled verbalizer actually calls (imported in its own module).
            provider_health.record_success()
            answer = "Sure - happy to help with your DSPM findings and risks."
            with patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value=answer)), \
                 patch("backend.copilot.service.call_ollama", new=AsyncMock(return_value=answer)):
                return _run(handle_chat(message, principal, conv, None))
        # Provider crashed: exercises the deterministic English fallback path.
        # Patch every model entry point so nothing touches a real Ollama.
        down = AsyncMock(side_effect=Exception("provider down"))
        with patch("backend.copilot.service.call_ollama", new=down), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=down):
            return _run(handle_chat(message, principal, conv, None))

    # 1 — hello reaches the English runtime
    def test_hello_is_english(self):
        p = self._principal()
        r = self._chat("Hello", "c1", p, healthy=True)
        self.assertEqual(r.language, "en")
        self.assertNotIn("Salam", r.answer)
        _assert_no_az_leak(self, r.answer)
        self.assertEqual((r.metadata or {}).get("brainmap_language"), "en")

    # 2 — repeated English hello varies in English
    def test_repeated_hello_varies_in_english(self):
        p = self._principal()
        first = self._chat("Hello", "c2", p)
        second = self._chat("Hello", "c2", p)
        self.assertEqual(first.language, "en")
        self.assertEqual(second.language, "en")
        self.assertNotIn("Yenə Salam", second.answer)
        self.assertNotEqual(first.answer, second.answer)
        _assert_no_az_leak(self, first.answer)
        _assert_no_az_leak(self, second.answer)

    # 3 — English status
    def test_english_status(self):
        p = self._principal()
        r = self._chat("How are u?", "c3", p)
        self.assertEqual(r.language, "en")
        _assert_no_az_leak(self, r.answer)

    # 4 — concise positive English capability
    def test_english_capability_is_concise_positive(self):
        p = self._principal()
        r = self._chat("What can u do?", "c4", p)
        self.assertEqual(r.language, "en")
        self.assertNotIn("Supported:", r.answer)
        self.assertNotIn("Unsupported", r.answer)
        self.assertNotIn("Dəstəklənir", r.answer)
        self.assertNotIn("export", r.answer.lower())  # no internal backend limitations
        self.assertTrue(any(w in r.answer.lower() for w in ("i can", "help")))
        _assert_no_az_leak(self, r.answer)

    # 5 — English language complaint
    def test_english_language_complaint(self):
        p = self._principal()
        r = self._chat("Why u speaking at azerbaijani?", "c5", p)
        self.assertEqual(r.language, "en")
        self.assertEqual(r.task_type, "language_complaint")
        _assert_no_az_leak(self, r.answer)

    # 6 — Azerbaijani still works when the user writes Azerbaijani
    def test_azerbaijani_input_still_azerbaijani(self):
        p = self._principal()
        for i, m in enumerate(("salam", "necəsən", "nə edə bilirsən?")):
            r = self._chat(m, f"c6-{i}", p)
            self.assertEqual(r.language, "az", m)

    # 7 — current-turn language beats previous
    def test_current_turn_beats_previous(self):
        p = self._principal()
        self.assertEqual(self._chat("salam", "c7a", p).language, "az")
        self.assertEqual(self._chat("What can you do?", "c7a", p).language, "en")

        p2 = self._principal()
        self.assertEqual(self._chat("Hello", "c7b", p2).language, "en")
        self.assertEqual(self._chat("nə edə bilirsən?", "c7b", p2).language, "az")

    # 8 — English remediation follow-up
    def test_english_remediation_followup(self):
        p = self._principal()
        first = self._chat("random high finding", "c8", p)
        second = self._chat("what should I do step by step?", "c8", p)
        self.assertEqual(second.language, "en")
        self.assertFalse((second.metadata or {}).get("provider_final_called"))
        _assert_no_az_leak(self, second.answer)

    # 9 — unknown fresh session defaults to English
    def test_unknown_fresh_session_defaults_english(self):
        p = self._principal()
        r = self._chat("???", "c9", p)
        self.assertEqual(r.language, "en")
        _assert_no_az_leak(self, r.answer or "")

    # 10 — AI reachability for natural routes when provider healthy
    def test_controlled_verbalizer_reachable_when_healthy(self):
        p = self._principal()
        for i, m in enumerate(("Hello", "How are u?", "What can u do?")):
            r = self._chat(m, f"c10-{i}", p, healthy=True)
            meta = r.metadata or {}
            self.assertEqual(r.language, "en", m)
            self.assertTrue(meta.get("controlled_verbalizer_allowed"), m)
            self.assertTrue(meta.get("controlled_verbalizer_called"), f"{m}: verbalizer not called")
            self.assertFalse(meta.get("provider_final_called"), m)
            _assert_no_az_leak(self, r.answer)

    def test_english_fallback_when_provider_unhealthy(self):
        p = self._principal()
        r = self._chat("Hello", "c10b", p)  # provider down
        self.assertEqual(r.language, "en")
        _assert_no_az_leak(self, r.answer)


if __name__ == "__main__":
    unittest.main()
