from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-verbalizer-rolebudget.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot import verbalizer  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


SCAN_ID = "verbalizer-rolebudget-scan-20260705"


def _run(coro):
    return asyncio.run(coro)


def _setup_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"vbz-role-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-05T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": 1, "critical": 1, "high": 0, "medium": 0, "low": 0},
            "files": [
                {
                    "path": "C:/Role/private_key_1.txt",
                    "name": "private_key_1.txt",
                    "source": "local",
                    "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
                    "risk": {"score": 99, "level": "CRITICAL", "reasons": ["private_key"]},
                }
            ],
        },
    )
    return Principal(subject=username, role="viewer", tenant_id=tenant_id), f"vbz-role-{tag}-{uuid.uuid4().hex}"


def _block_non_verbalizer_providers():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final/translation provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class ProviderRoleBudgetSummaryTests(unittest.TestCase):
    def test_summary_verbalizer_only(self) -> None:
        summary = verbalizer.provider_role_budget_summary(
            verbalizer_call_count=1, fast_verbalizer_used=True
        )
        self.assertEqual(summary["verbalizer_call_count"], 1)
        self.assertEqual(summary["planner_call_count"], 0)
        self.assertEqual(summary["final_provider_call_count"], 0)
        self.assertEqual(summary["translator_call_count"], 0)
        self.assertEqual(summary["provider_call_count"], 1)
        self.assertFalse(summary["provider_planning_called"])
        self.assertFalse(summary["provider_final_called"])
        self.assertFalse(summary["translator_called"])
        self.assertTrue(summary["fast_verbalizer_used"])

    def test_summary_total_across_roles(self) -> None:
        summary = verbalizer.provider_role_budget_summary(
            verbalizer_call_count=1,
            arbiter_call_count=1,
            planner_call_count=1,
            final_provider_call_count=1,
            translator_call_count=1,
        )
        self.assertEqual(summary["provider_call_count"], 5)
        self.assertTrue(summary["provider_planning_called"])
        self.assertTrue(summary["provider_final_called"])
        self.assertTrue(summary["translator_called"])

    def test_fallback_metadata_has_zero_verbalizer_budget(self) -> None:
        summary = verbalizer.provider_role_budget_summary(
            verbalizer_call_count=0, fast_verbalizer_fallback_used=True
        )
        self.assertEqual(summary["verbalizer_call_count"], 0)
        self.assertEqual(summary["provider_call_count"], 0)
        self.assertTrue(summary["fast_verbalizer_fallback_used"])


class RoleBudgetMetadataForSocialProviderTests(unittest.TestCase):
    def _latest_audit(self, principal: Principal) -> dict:
        return read_audit_log(principal.tenant_id, limit=1)[0]["detail"]

    def test_role_budget_metadata_for_social_provider(self) -> None:
        principal, conv_id = _setup_tenant("social-provider")

        async def fake_provider(prompt, request):
            return "Çox sağ ol 🙂 Qısa kömək etməyə hazıram."

        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=fake_provider,
        ):
            _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))

        audit = self._latest_audit(principal)
        # Verbalizer role budget is spent, but no other provider role is.
        self.assertEqual(audit.get("verbalizer_call_count"), 1, audit)
        self.assertEqual(audit.get("planner_call_count"), 0, audit)
        self.assertEqual(audit.get("final_provider_call_count"), 0, audit)
        self.assertEqual(audit.get("translator_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        self.assertTrue(audit.get("fast_verbalizer_used"), audit)

        summary = audit.get("provider_role_budget_summary")
        self.assertIsInstance(summary, dict)
        self.assertEqual(summary.get("provider_call_count"), 1, summary)
        self.assertEqual(summary.get("planner_call_count"), 0, summary)
        self.assertEqual(summary.get("final_provider_call_count"), 0, summary)
        self.assertFalse(summary.get("provider_final_called"), summary)
        self.assertFalse(summary.get("provider_planning_called"), summary)

    def test_role_budget_metadata_for_social_fallback(self) -> None:
        principal, conv_id = _setup_tenant("social-fallback")
        p1, p2, p3 = _block_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))

        audit = self._latest_audit(principal)
        self.assertEqual(audit.get("verbalizer_call_count"), 0, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertTrue(audit.get("fast_verbalizer_fallback_used"), audit)
        summary = audit.get("provider_role_budget_summary")
        self.assertIsInstance(summary, dict)
        self.assertEqual(summary.get("provider_call_count"), 0, summary)


if __name__ == "__main__":
    unittest.main()
