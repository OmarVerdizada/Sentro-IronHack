from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-english-first-real-ui.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot import provider_health  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user  # noqa: E402


AZ_CANNED_FRAGMENTS = (
    "Salam",
    "Yenə Salam",
    "buradayam",
    "hazıram",
    "İstəsən",
    "Dəstəklənir",
    "Dəstəklənmir",
    "tapıntı",
    "Cavabı Azərbaycan dilində",
    "Azərbaycan dilində cavab verəcəyəm",
    "təhlükəsiz şəkildə davam etdirirəm",
)


def _run(coro):
    return asyncio.run(coro)


def _principal(label: str) -> Principal:
    return Principal(f"english-real-ui-{label}", "viewer", f"english-real-ui-tenant-{label}")


def _assert_english(test: unittest.TestCase, response) -> None:
    test.assertEqual(response.language, "en", response)
    answer = response.answer or ""
    for fragment in AZ_CANNED_FRAGMENTS:
        test.assertNotIn(fragment, answer, f"Azerbaijani canned fragment leaked: {fragment!r}\n{answer}")


class EnglishFirstRealUiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.tenant_id = "english-first-real-ui-http"
        cls.username = "english-first-real-ui-user"
        try:
            create_tenant(cls.tenant_id, cls.tenant_id)
        except Exception:
            pass
        try:
            create_user(cls.username, hash_password("Password123"), "viewer", cls.tenant_id, cls.username)
        except Exception:
            pass
        cls.headers = {"Authorization": f"Bearer {create_token(cls.username, 'viewer', cls.tenant_id)}"}

    def setUp(self) -> None:
        provider_health.reset()

    def tearDown(self) -> None:
        provider_health.reset()

    def _chat(
        self,
        message: str,
        conv_id: str,
        *,
        selected_language: str | None = None,
        selected_language_source: str | None = None,
        healthy: bool = False,
    ):
        if healthy:
            provider_health.record_success()
            answer = "Sure - I can help with DSPM findings, risks, and remediation steps."
            with patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(return_value=answer)), \
                 patch("backend.copilot.service.call_ollama", new=AsyncMock(return_value=answer)):
                return _run(
                    handle_chat(
                        message,
                        _principal(conv_id),
                        conv_id,
                        None,
                        selected_language=selected_language,
                        selected_language_source=selected_language_source,
                    )
                )
        down = AsyncMock(side_effect=Exception("provider down"))
        with patch("backend.copilot.controlled_verbalizer.call_ollama", new=down), \
             patch("backend.copilot.service.call_ollama", new=down):
            return _run(
                handle_chat(
                    message,
                    _principal(conv_id),
                    conv_id,
                    None,
                    selected_language=selected_language,
                    selected_language_source=selected_language_source,
                )
            )

    def test_exact_failing_transcript_no_longer_switches_english_to_az(self):
        conv = "exact-transcript"
        first = self._chat("salam", conv)
        self.assertEqual(first.language, "az")

        english_messages = (
            "hello",
            "Hello?",
            "hello",
            "hello",
            "how are u?",
            "speak english",
            "english!",
            "ingilis dilində cavab verməliydin",
            "yox azərbaycan dilində danışma",
        )
        answers = []
        for message in english_messages:
            response = self._chat(message, conv)
            answers.append(response.answer)
            _assert_english(self, response)

        self.assertGreater(len(set(answers[:4])), 1, answers[:4])

    def test_frontend_payload_does_not_force_az_by_default(self):
        # The SENTRO frontend never sends selected_language, so the backend
        # auto-detects per message and nothing can force Azerbaijani.
        app_js = Path("frontend/app.js").read_text(encoding="utf-8")
        self.assertNotIn('selected_language: "az"', app_js)
        self.assertNotIn('const COPILOT_DEFAULT_LANGUAGE = "az"', app_js)
        self.assertNotRegex(app_js, r"localStorage\.getItem\([^)]*language")
        self.assertNotRegex(app_js, r"sessionStorage\.getItem\([^)]*language")

    def test_backend_ignores_stale_az_when_current_instruction_is_english(self):
        explicit = self._chat("speak english", "stale-az-explicit", selected_language="az")
        _assert_english(self, explicit)
        self.assertEqual((explicit.metadata or {}).get("language_decision_source"), "explicit_user_override")

        legacy = self._chat("hello", "stale-az-legacy", selected_language="az")
        _assert_english(self, legacy)
        self.assertEqual((legacy.metadata or {}).get("language_decision_source"), "current_turn")

    def test_backend_honors_real_explicit_az_selection_source(self):
        clear_english = self._chat(
            "hello",
            "explicit-az-clear-english",
            selected_language="az",
            selected_language_source="explicit_user_selection",
        )
        _assert_english(self, clear_english)

        ambiguous = self._chat(
            "ok",
            "explicit-az-ambiguous",
            selected_language="az",
            selected_language_source="explicit_user_selection",
        )
        self.assertEqual(ambiguous.language, "az")

    def test_capability_concise_positive_english(self):
        response = self._chat("What can u do?", "capability-default")
        _assert_english(self, response)
        self.assertIn("I can help you understand DSPM scan results", response.answer or "")
        self.assertNotIn("Supported:", response.answer or "")
        self.assertNotIn("Unsupported:", response.answer or "")

    def test_limitation_request_can_show_limitations_in_english(self):
        response = self._chat("What are your limitations?", "limitations-default")
        _assert_english(self, response)
        answer = response.answer or ""
        self.assertTrue("Unsupported:" in answer or "limitations" in answer.lower() or "cannot" in answer.lower())
        self.assertNotIn("Dəstəklənir", answer)

    def test_ai_reachability_for_safe_natural_routes_when_healthy(self):
        for index, message in enumerate(("hello", "how are u?", "what can u do?", "why are you speaking Azerbaijani?")):
            response = self._chat(message, f"ai-reach-{index}", healthy=True)
            _assert_english(self, response)
            meta = response.metadata or {}
            self.assertTrue(meta.get("controlled_verbalizer_allowed"), (message, meta))
            self.assertTrue(meta.get("controlled_verbalizer_called"), (message, meta))
            self.assertFalse(meta.get("provider_final_called"), (message, meta))

    def test_azerbaijani_current_input_still_works_then_english_current_input_wins(self):
        conv = "az-then-en"
        for message in ("salam", "necəsən", "nə edə bilirsən?"):
            response = self._chat(message, conv)
            self.assertEqual(response.language, "az", (message, response.answer))

        english = self._chat("What can you do?", conv)
        _assert_english(self, english)

    def test_real_http_legacy_selected_language_does_not_force_az(self):
        conv = "http-legacy-selected-az"
        response = self.client.post(
            "/api/v1/copilot/chat",
            headers=self.headers,
            json={"message": "speak english", "conversation_id": conv, "selected_language": "az"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["language"], "en")
        for fragment in AZ_CANNED_FRAGMENTS:
            self.assertNotIn(fragment, data.get("answer") or "")

        session = _run(load_session_context(Principal(self.username, "viewer", self.tenant_id), conv))
        self.assertNotEqual(session.get("selected_language"), "az")


if __name__ == "__main__":
    unittest.main()
