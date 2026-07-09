from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt7-complaint.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.guardrails import (  # noqa: E402
    PROVIDER_UNAVAILABLE_AZ,
    PROVIDER_UNAVAILABLE_EN,
    PROVIDER_UNAVAILABLE_RU,
    provider_unavailable_answer,
)
from backend.copilot.language_validator import ensure_final_response_language  # noqa: E402
from backend.copilot.service import _complaint_repair_answer, handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user  # noqa: E402

_COMPLAINT_MSG = "azərbaycan dili seçənəyi var niyə ingilis dilində danışırsan?"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id, username):
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _ensure_user(tenant_id, username):
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


def _no_provider():
    return (
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("lang provider called"))),
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
    )


class LanguageComplaintRouteTests(unittest.TestCase):
    def test_language_complaint_az_no_retrieval(self):
        tenant_id, username = "prompt7-lc-az", "prompt7-lc-az-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"lc-az-{uuid.uuid4().hex}"
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat(_COMPLAINT_MSG, principal, conv_id, None, selected_language="az"))
        answer = response.answer or ""
        self.assertEqual(response.intent, "language_complaint")
        self.assertEqual(response.tools_used, [])
        self.assertEqual(response.language, "az")
        self.assertIn("Haqlısınız", answer)
        # No English paragraph, no ASCII-AZ.
        self.assertNotIn("I can help", answer)
        for bad in ("secilmis", "istifade", "sualini", "yazin"):
            self.assertNotIn(bad, answer.lower())

    def test_language_complaint_en_selected_returns_english(self):
        tenant_id, username = "prompt7-lc-en", "prompt7-lc-en-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"lc-en-{uuid.uuid4().hex}"
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat("Why are you speaking Azerbaijani?", principal, conv_id, None, selected_language="en"))
        answer = response.answer or ""
        self.assertEqual(response.intent, "language_complaint")
        self.assertEqual(response.language, "en")
        self.assertTrue("English" in answer or "requested language" in answer, answer)
        self.assertNotIn("Haqlısınız", answer)

    def test_russian_provider_unavailable_fallback_is_russian(self):
        self.assertEqual(provider_unavailable_answer("ru"), PROVIDER_UNAVAILABLE_RU)
        self.assertNotEqual(PROVIDER_UNAVAILABLE_RU, PROVIDER_UNAVAILABLE_EN)
        self.assertNotEqual(PROVIDER_UNAVAILABLE_RU, PROVIDER_UNAVAILABLE_AZ)
        # Terminal validator does not mangle a Russian fallback into English/AZ.
        self.assertEqual(ensure_final_response_language(PROVIDER_UNAVAILABLE_RU, "ru"), PROVIDER_UNAVAILABLE_RU)

    def test_complaint_repair_az_uses_clean_azerbaijani_wording(self):
        answer = _complaint_repair_answer("az", {"last_requested_limit": 2})
        self.assertIn("seçilmiş tapıntı kontekstindən", answer.lower())
        self.assertIn("say, siyahı və ya müqayisə sualını", answer.lower())
        self.assertNotIn("Seçilmiş finding", answer)
        self.assertNotIn("Count, list", answer)
        self.assertNotIn("compare sual", answer)


if __name__ == "__main__":
    unittest.main()
