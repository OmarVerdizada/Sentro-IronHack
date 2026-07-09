from __future__ import annotations

import asyncio
import os
import re
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-p4ab-followups.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


FORBIDDEN_FALLBACK = "Bu cavabı təhlükəsiz və qısa formada saxlayıram"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str | None = None) -> Principal:
    return Principal(subject=username or f"{tenant_id}-viewer", role="viewer", tenant_id=tenant_id)


def _setup_scan(tenant_id: str) -> None:
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files = [
        {
            "path": "C:/DSPM/meeting_notes_board_005.pdf",
            "name": "meeting_notes_board_005.pdf",
            "source": "local",
            "findings": [
                {"type": "confidential_keyword", "risk": "MEDIUM", "description": "confidential marker", "count": 1},
                {"type": "email", "risk": "MEDIUM", "description": "email address", "count": 1},
            ],
            "risk": {"score": 65.0, "level": "MEDIUM", "reasons": ["confidential_keyword", "email"]},
        },
        {
            "path": "C:/DSPM/meeting_notes_m&a_005.docx",
            "name": "meeting_notes_m&a_005.docx",
            "source": "local",
            "findings": [
                {"type": "azerbaijan_fin", "risk": "HIGH", "description": "finance context", "count": 1},
                {"type": "confidential_keyword", "risk": "HIGH", "description": "confidential marker", "count": 1},
                {"type": "credit_card", "risk": "HIGH", "description": "payment card", "count": 1},
                {"type": "email", "risk": "HIGH", "description": "email address", "count": 1},
            ],
            "risk": {"score": 80.0, "level": "HIGH", "reasons": ["azerbaijan_fin", "confidential_keyword", "credit_card", "email"]},
        },
        {
            "path": "C:/DSPM/_manifest.json",
            "name": "_manifest.json",
            "source": "local",
            "findings": [
                {"type": "ml_finance_context", "risk": "HIGH", "description": "finance context", "count": 1},
                {"type": "payroll_context", "risk": "HIGH", "description": "payroll context", "count": 1},
            ],
            "risk": {"score": 80.0, "level": "HIGH", "reasons": ["ml_finance_context", "payroll_context"]},
        },
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": "20260701113330476340",
            "timestamp": "2026-07-01T11:33:30+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": 2, "medium": 1, "low": 0},
            "files": files,
        },
    )


def _filename_from_answer(answer: str) -> str:
    match = re.search(r"([\w&.-]+\.(?:pdf|docx|json|txt|env|yaml|yml|csv|xlsx))", answer)
    return match.group(1) if match else ""


class P4ABStructuredFollowupRegressionTests(unittest.TestCase):
    def _chat(self, principal: Principal, conv_id: str, message: str, *, controlled_provider=None):
        patches = [
            patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
        ]
        if controlled_provider is not None:
            patches.append(patch("backend.copilot.controlled_verbalizer.call_ollama", new=controlled_provider))
        with patch.dict(os.environ, {"COPILOT_CONTROLLED_VERBALIZER": "1"}):
            exits = [p.start() for p in patches]
            try:
                return _run(handle_chat(message, principal, conv_id, None, selected_language="az"))
            finally:
                for p in reversed(patches):
                    p.stop()

    def _prime_medium_selection(self, tenant_id: str, conv_id: str):
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)
        self._chat(principal, conv_id, "salam", controlled_provider=AsyncMock(return_value="Salam, buradayam. Hansı riskə baxaq?"))
        first = self._chat(principal, conv_id, "medium bir risk haqqında məlumat ver")
        self.assertIn("meeting_notes_board_005.pdf", first.answer)
        return principal, first

    def _assert_structured_remediation(self, response, filename: str, severity: str):
        answer = response.answer or ""
        metadata = response.metadata or {}
        self.assertIn(filename, answer)
        self.assertIn(severity, answer)
        self.assertTrue(any(term in answer.lower() for term in ("addım", "step", "remediation", "tövsiy", "yoxlama")))
        self.assertTrue("20260701113330476340" in answer or "Metrik" in answer or "Metric" in answer)
        self.assertNotIn(FORBIDDEN_FALLBACK, answer)
        self.assertNotIn("Hansı tapıntı", answer)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_fallback_used"), False, metadata)
        self.assertEqual(metadata.get("brainmap_evidence_required"), True, metadata)
        self.assertEqual(metadata.get("brainmap_selected_finding_allowed"), True, metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
        self.assertIn(metadata.get("brainmap_situation_family"), {"PROFESSIONAL_WORKFLOW", "TASK_FRAME"}, metadata)

    def test_medium_selected_finding_then_step_by_step_remediation(self):
        tenant_id = f"p4ab-medium-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal, _first = self._prime_medium_selection(tenant_id, conv_id)

        response = self._chat(principal, conv_id, "nə etməliyəmsə step by step başa sal")

        self._assert_structured_remediation(response, "meeting_notes_board_005.pdf", "MEDIUM")

    def test_short_followups_reuse_selected_finding(self):
        followups = [
            "step by step başa sal",
            "nə etməliyəm",
            "nə məsləhət görürsən",
            "what i must do",
            "what should I do",
            "how to fix it",
        ]
        for followup in followups:
            tenant_id = f"p4ab-short-{uuid.uuid4().hex[:8]}"
            conv_id = f"{tenant_id}-conversation"
            principal, _first = self._prime_medium_selection(tenant_id, conv_id)
            with self.subTest(followup=followup):
                response = self._chat(principal, conv_id, followup)
                self._assert_structured_remediation(response, "meeting_notes_board_005.pdf", "MEDIUM")

    def test_random_high_then_advice_uses_same_selected_high_finding(self):
        tenant_id = f"p4ab-high-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        first = self._chat(principal, conv_id, "random bir high tapıntı ver")
        selected = _filename_from_answer(first.answer or "")
        self.assertTrue(selected, first.answer)
        second = self._chat(principal, conv_id, "nə məsləhət görürsən")

        self._assert_structured_remediation(second, selected, "HIGH")

    def test_explicit_filename_overrides_high_scope(self):
        tenant_id = f"p4ab-explicit-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        self._chat(principal, conv_id, "random bir high tapıntı ver")
        response = self._chat(principal, conv_id, "meeting_notes_m&a_005.docx bunun haqqında")

        answer = response.answer or ""
        self.assertIn("meeting_notes_m&a_005.docx", answer)
        self.assertNotIn("_manifest.json - HIGH", answer)

    def test_clarification_only_when_no_selected_finding_exists(self):
        tenant_id = f"p4ab-none-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        response = self._chat(principal, conv_id, "nə etməliyəm")
        answer = response.answer or ""

        self.assertIn("tapıntı", answer.lower())
        self.assertTrue("fayl" in answer.lower() or "seç" in answer.lower())
        self.assertNotIn(FORBIDDEN_FALLBACK, answer)

    def test_forbidden_fallback_text_never_visible_on_verbalizer_failures(self):
        async def failing_provider(*_args, **_kwargs):
            raise RuntimeError("verbalizer unavailable")

        tenant_id = f"p4ab-forbid-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        for message in ("nə etməliyəm", "step by step başa sal", "what i must do"):
            with self.subTest(message=message):
                response = self._chat(principal, f"{conv_id}-{uuid.uuid4().hex[:4]}", message, controlled_provider=AsyncMock(side_effect=failing_provider))
                self.assertNotIn(FORBIDDEN_FALLBACK, response.answer or "")

    def test_p4ab_metadata_for_selected_finding_remediation(self):
        tenant_id = f"p4ab-meta-{uuid.uuid4().hex[:8]}"
        conv_id = f"{tenant_id}-conversation"
        principal, _first = self._prime_medium_selection(tenant_id, conv_id)

        response = self._chat(principal, conv_id, "what i must do")
        metadata = response.metadata or {}

        self.assertEqual(metadata.get("brainmap_used"), True, metadata)
        self.assertIn(metadata.get("brainmap_situation_family"), {"PROFESSIONAL_WORKFLOW", "TASK_FRAME"}, metadata)
        self.assertEqual(metadata.get("brainmap_evidence_required"), True, metadata)
        self.assertEqual(metadata.get("brainmap_selected_finding_allowed"), True, metadata)
        self.assertEqual(metadata.get("brainmap_provider_final_allowed"), False, metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)


if __name__ == "__main__":
    unittest.main()
