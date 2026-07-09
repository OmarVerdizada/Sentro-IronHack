from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prof.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import save_session_context, load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_tenant(tenant_id: str, username: str) -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files = [
        {"path": "C:/Prof/key.txt", "name": "key.txt", "source": "local",
         "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
         "risk": {"score": 95, "level": "CRITICAL", "reasons": ["key"], "remediation": {"actions": ["Rotate"]}}},
        {"path": "C:/Prof/card.txt", "name": "card.txt", "source": "local",
         "findings": [{"type": "credit_card", "risk": "CRITICAL", "count": 1}],
         "risk": {"score": 92, "level": "CRITICAL", "reasons": ["card"], "remediation": {"actions": ["Mask"]}}},
        {"path": "C:/Prof/mail.txt", "name": "mail.txt", "source": "local",
         "findings": [{"type": "email", "risk": "HIGH", "count": 1}],
         "risk": {"score": 60, "level": "HIGH", "reasons": ["email"], "remediation": {"actions": ["Mask"]}}},
        # A HIGH (non-critical) credential so global vs critical scope differ.
        {"path": "C:/Prof/pass.txt", "name": "pass.txt", "source": "local",
         "findings": [{"type": "password", "risk": "HIGH", "count": 1}],
         "risk": {"score": 70, "level": "HIGH", "reasons": ["password"], "remediation": {"actions": ["Rotate"]}}},
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 2, "high": 2, "medium": 0, "low": 0},
            "files": files,
        },
    )


def _seed_context(principal: Principal, conv_id: str) -> None:
    items = [
        {"index": 1, "id": "key.txt", "name": "key.txt", "severity": "CRITICAL", "risk_score": 95,
         "risk_types": ["private_key"], "source_type": "finding"},
        {"index": 2, "id": "card.txt", "name": "card.txt", "severity": "CRITICAL", "risk_score": 92,
         "risk_types": ["credit_card"], "source_type": "finding"},
        {"index": 3, "id": "mail.txt", "name": "mail.txt", "severity": "HIGH", "risk_score": 60,
         "risk_types": ["email"], "source_type": "finding"},
    ]
    context = {
        "version": 1,
        "conversation_id": conv_id,
        "tenant_id": principal.tenant_id,
        "user_id": principal.subject,
        "last_result_type": "critical_findings_list",
        "last_requested_severity": "CRITICAL",
        "last_requested_limit": 3,
        "last_total_count": 3,
        "last_shown_items": items,
        "last_item": items[-1],
        "last_answer_text": "Kritik tapıntılar: key.txt, card.txt, mail.txt. Bu tapıntılar həssas məlumat ehtiva edir.",
        "last_answer_summary": "Kritik tapıntılar siyahısı.",
        "last_language": "az",
        "user_language": "az",
        "answer_language": "az",
        "response_language": "az",
        "language_preference": "az",
        "last_active": "2026-07-02T00:00:00+00:00",
        "updated_at": "2026-07-02T00:00:00+00:00",
    }
    _run(save_session_context(principal, conv_id, context))


def _patched():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class ProfessionalFollowupTests(unittest.TestCase):
    def _chat(self, principal, conv_id, message, language="az"):
        p1, p2, p3 = _patched()
        with p1, p2, p3:
            return _run(handle_chat(message, principal, conv_id, None, selected_language=language))

    def _fresh(self, tag):
        tenant_id = f"prof-{tag}"
        username = f"prof-{tag}-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prof-{tag}-{uuid.uuid4().hex}"
        _seed_context(principal, conv_id)
        return principal, conv_id

    def test_riskiest_item(self):
        principal, conv_id = self._fresh("riskiest")
        resp = self._chat(principal, conv_id, "onlardan ən risklisi hansıdır?")
        self.assertEqual(resp.task_type, "riskiest_item")
        self.assertIn("key.txt", resp.answer)
        self.assertEqual(resp.language, "az")
        self.assertEqual(resp.metadata.get("provider_call_count", 0) if resp.metadata else 0, 0)

    def test_triage_what_should_i_fix_first(self):
        principal, conv_id = self._fresh("triage")
        resp = self._chat(principal, conv_id, "what should I fix first?", language="en")
        self.assertEqual(resp.task_type, "fix_now_top_risks")
        self.assertIn("key.txt", resp.answer)
        self.assertIn("1.", resp.answer)

    def test_triage_az_prioritize(self):
        principal, conv_id = self._fresh("triage-az")
        resp = self._chat(principal, conv_id, "prioritetləşdir")
        self.assertEqual(resp.task_type, "fix_now_top_risks")

    def test_condense_previous(self):
        principal, conv_id = self._fresh("condense")
        resp = self._chat(principal, conv_id, "əvvəlki cavabı qısa de")
        self.assertEqual(resp.task_type, "condense_previous")
        self.assertIn("Qısaca", resp.answer)

    def test_risk_type_breakdown_secret(self):
        principal, conv_id = self._fresh("breakdown")
        resp = self._chat(principal, conv_id, "bu kritikdən neçə dənəsi secret-dir?")
        self.assertEqual(resp.task_type, "risk_type_breakdown")
        # Two critical findings; one is credential (private_key).
        self.assertIn("1", resp.answer)
        self.assertIn("credential", resp.answer)
        # Evidence must name the scan it counted from.
        self.assertIn(f"{principal.tenant_id}-scan", resp.answer)
        self.assertIn("kritik", resp.answer)
        self.assertEqual(resp.tools_used, ["structured_count_findings"])

    def test_risk_type_breakdown_english_credentials(self):
        principal, conv_id = self._fresh("breakdown-en")
        resp = self._chat(principal, conv_id, "which findings are credentials?", language="en")
        self.assertEqual(resp.task_type, "risk_type_breakdown")
        self.assertIn("credential", resp.answer)

    def test_breakdown_global_scope_does_not_inherit_session_severity(self):
        # Prior list was CRITICAL, but "which findings are credentials?" has no
        # severity and no back-reference -> must count globally, not just critical.
        principal, conv_id = self._fresh("breakdown-global")
        resp = self._chat(principal, conv_id, "which findings are credentials?", language="en")
        self.assertEqual(resp.task_type, "risk_type_breakdown")
        # Global credentials = private_key + password = 2 (critical-only would be 1).
        self.assertIn("2", resp.answer)
        self.assertIn("total", resp.answer)

    def test_manager_summary(self):
        principal, conv_id = self._fresh("manager")
        resp = self._chat(principal, conv_id, "bu tapıntı üçün manager summary ver")
        self.assertEqual(resp.task_type, "manager_summary")
        self.assertIn("mail.txt", resp.answer)
        self.assertIn("Biznes təsiri", resp.answer)

    def test_technical_remediation(self):
        principal, conv_id = self._fresh("technical")
        resp = self._chat(principal, conv_id, "technical remediation ver")
        self.assertEqual(resp.task_type, "technical_remediation")
        self.assertIn("mail.txt", resp.answer)

    def test_riskiest_missing_context_asks_clarification(self):
        # "onlardan ən risklisi" with NO prior list -> smart clarification,
        # not a provider call and not an invented finding.
        tenant_id = "prof-clarify"
        username = "prof-clarify-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prof-clarify-{uuid.uuid4().hex}"
        resp = self._chat(principal, conv_id, "onlardan ən risklisi hansıdır?")
        self.assertEqual(resp.task_type, "clarification_followup")
        self.assertIn("tapıntı siyahısı yoxdur", resp.answer)
        self.assertEqual(resp.tools_used, [])

    def test_compare_latest_scan_with_previous(self):
        # Compare route stays deterministic; no professional-followup hijack.
        principal, conv_id = self._fresh("compare")
        p1, p2, p3 = _patched()
        with p2, p3:
            resp = _run(handle_chat("compare latest scan with previous scan", principal, conv_id, None, selected_language="en"))
        self.assertNotIn(resp.task_type, {"riskiest_item", "triage_priorities", "risk_type_breakdown"})

    def test_no_context_defers_gracefully(self):
        # A fresh superlative with NO back-reference and NO list must defer, not
        # be hijacked as a professional followup.
        from backend.copilot import professional_workflows as prof
        self.assertIsNone(prof.detect_professional_followup("ən riskli tapıntı hansıdır?", None))
        self.assertIsNone(prof.detect_professional_followup("ən riskli tapıntı hansıdır?", {"last_shown_items": []}))
        # It routes to the general/provider path, not our handler.
        tenant_id = "prof-empty"
        username = "prof-empty-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prof-empty-{uuid.uuid4().hex}"
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(return_value="Naməlum.")):
            resp = _run(handle_chat("ən riskli tapıntı hansıdır?", principal, conv_id, None, selected_language="az"))
        self.assertNotEqual(resp.task_type, "riskiest_item")


if __name__ == "__main__":
    unittest.main()
