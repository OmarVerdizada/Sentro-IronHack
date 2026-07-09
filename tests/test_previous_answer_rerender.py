from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt7-rerender.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import save_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user  # noqa: E402

_RERENDER_MSG = "Az əvvəl verdiyin cavabı Azərbaycan dilində ver"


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


def _seed(principal, conv_id, context):
    base = {
        "version": 1,
        "conversation_id": conv_id,
        "tenant_id": principal.tenant_id,
        "user_id": principal.subject,
        "selected_language": "az",
        "response_language": "az",
    }
    base.update(context)
    _run(save_session_context(principal, conv_id, base))


class PreviousAnswerRerenderTests(unittest.TestCase):
    def test_rerender_from_structured_remediation_payload(self):
        tenant_id, username = "prompt7-rr-struct", "prompt7-rr-struct-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"rr-struct-{uuid.uuid4().hex}"
        _seed(principal, conv_id, {
            "last_answer_structured_payload": {
                "answer_type": "step_by_step_remediation",
                "scan_id": "test-scan",
                "items": [{
                    "id": "finding-1",
                    "name": "payroll.csv",
                    "severity": "HIGH",
                    "risk_score": 80,
                    "risk_types": ["ml_finance_context", "payroll_context"],
                }],
            },
        })
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat(_RERENDER_MSG, principal, conv_id, None, selected_language="az"))
        answer = response.answer or ""
        self.assertEqual(response.intent, "translate_previous_answer")
        self.assertEqual(response.tools_used, [])
        self.assertEqual(response.language, "az")
        self.assertIn("payroll.csv", answer)
        # Governance / access remediation, and NOT secret rotation.
        self.assertNotIn("rotate", answer.lower())
        self.assertTrue("least-privilege" in answer.lower() or "least privilege" in answer.lower() or "retention" in answer.lower())

    def test_rerender_from_text_fallback(self):
        tenant_id, username = "prompt7-rr-text", "prompt7-rr-text-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"rr-text-{uuid.uuid4().hex}"
        _seed(principal, conv_id, {
            "last_answer_text": "High severity findings were detected and require review.",
        })
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat(_RERENDER_MSG, principal, conv_id, None, selected_language="az"))
        answer = response.answer or ""
        self.assertEqual(response.intent, "translate_previous_answer")
        self.assertEqual(response.tools_used, [])
        # Not a generic complaint repair.
        self.assertNotIn("Haqlısınız", answer)
        self.assertNotIn("Haqlısan", answer)
        # Azerbaijani content, no English paragraph.
        self.assertTrue(any(ch in answer for ch in "əıöüçşğ"))
        self.assertNotIn("High severity findings were detected", answer)

    def test_rerender_no_previous_answer_asks_for_text(self):
        tenant_id, username = "prompt7-rr-empty", "prompt7-rr-empty-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"rr-empty-{uuid.uuid4().hex}"
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat(_RERENDER_MSG, principal, conv_id, None, selected_language="az"))
        answer = response.answer or ""
        self.assertEqual(response.intent, "translate_previous_answer")
        self.assertEqual(response.tools_used, [])
        self.assertIn("göndər", answer.lower())
        self.assertNotIn("dashboard məlumatlarına əsasən", answer.lower())

    def test_rerender_wins_over_complaint_repair(self):
        tenant_id, username = "prompt7-rr-priority", "prompt7-rr-priority-viewer"
        principal = _principal(tenant_id, username)
        _ensure_user(tenant_id, username)
        conv_id = f"rr-priority-{uuid.uuid4().hex}"
        _seed(principal, conv_id, {"last_answer_text": "Some previous answer text."})
        p1, p2, p3 = _no_provider()
        with p1, p2, p3:
            response = _run(handle_chat("Az əvvəl verdiyin cavabı azərbaycan dilində ver", principal, conv_id, None, selected_language="az"))
        self.assertEqual(response.intent, "translate_previous_answer")
        self.assertEqual(response.task_type, "rerender_previous_answer")
        self.assertEqual(response.tools_used, [])


if __name__ == "__main__":
    unittest.main()
