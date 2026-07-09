from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-fast-verbalizer.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


SCAN_ID = "fast-verbalizer-scan-20260704"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"verbalizer-{tag}-{uuid.uuid4().hex[:8]}"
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
            "path": f"C:/Verbalizer/Critical/private_key_{index}.txt",
            "name": f"private_key_{index}.txt",
            "source": "local",
            "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
            "risk": {"score": 99 - index, "level": "CRITICAL", "reasons": ["private_key"]},
        }
        for index in range(1, 5)
    ]
    files.extend(
        [
            {
                "path": f"C:/Verbalizer/Medium/medium_{index}.txt",
                "name": f"medium_{index}.txt",
                "source": "local",
                "findings": [{"type": "email", "risk": "MEDIUM", "count": 1}],
                "risk": {"score": 50, "level": "MEDIUM", "reasons": ["email"]},
            }
            for index in range(1, 3)
        ]
    )
    files.append(
        {
            "path": "C:/Verbalizer/Low/low_1.txt",
            "name": "low_1.txt",
            "source": "local",
            "findings": [{"type": "internal_only", "risk": "LOW", "count": 1}],
            "risk": {"score": 20, "level": "LOW", "reasons": ["internal_only"]},
        }
    )
    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-04T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 4, "high": 0, "medium": 2, "low": 1},
            "files": files,
        },
    )
    return _principal(tenant_id, username), f"verbalizer-{tag}-{uuid.uuid4().hex}"


def _patch_non_verbalizer_providers():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final/translation provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class FastVerbalizerIntegrationTests(unittest.TestCase):
    def _latest_audit(self, principal: Principal) -> dict:
        return read_audit_log(principal.tenant_id, limit=1)[0]["detail"]

    def test_social_praise_uses_verbalizer_when_enabled(self) -> None:
        principal, conv_id = _setup_tenant("enabled")

        async def fake_provider(prompt, request):
            return "Çox sağ ol 🙂 DSPM riskləri ilə bağlı qısa kömək etməyə hazıram."

        p1, p2, p3 = _patch_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=fake_provider,
        ):
            response = _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))

        audit = self._latest_audit(principal)
        self.assertEqual(response.answer, "Çox sağ ol 🙂 DSPM riskləri ilə bağlı qısa kömək etməyə hazıram.")
        self.assertTrue(audit.get("fast_verbalizer_used"), audit)
        self.assertEqual(audit.get("verbalizer_call_count"), 1, audit)
        self.assertEqual(audit.get("planner_call_count"), 0, audit)
        self.assertEqual(audit.get("final_provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        self.assertNotIn("scan", response.answer.lower())
        self.assertNotIn("report", response.answer.lower())

    def test_social_praise_falls_back_when_disabled(self) -> None:
        principal, conv_id = _setup_tenant("disabled")
        p1, p2, p3 = _patch_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), p1, p2, p3, patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            response = _run(handle_chat("çox ağıllısan", principal, conv_id, None, selected_language="az"))

        audit = self._latest_audit(principal)
        self.assertIn("DSPM", response.answer or "")
        self.assertFalse(audit.get("fast_verbalizer_enabled"), audit)
        self.assertFalse(audit.get("fast_verbalizer_used"), audit)
        self.assertTrue(audit.get("fast_verbalizer_fallback_used"), audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_thanks_uses_safe_fallback_or_verbalizer(self) -> None:
        principal, conv_id = _setup_tenant("thanks")
        p1, p2, p3 = _patch_non_verbalizer_providers()
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), p1, p2, p3:
            response = _run(handle_chat("sağ ol", principal, conv_id, None, selected_language="az"))

        self.assertLessEqual(len((response.answer or "").split()), 20)
        self.assertNotIn("scan yoxladım", response.answer or "")
        self.assertNotIn("report hazırdır", response.answer or "")

    def test_factual_routes_do_not_call_verbalizer(self) -> None:
        messages = [
            "medium və low neçədir",
            "show 3 critical findings",
            "nə dəyişib",
            "ilk nəyi düzəldim",
            "full link ver",
            "önçük nədir",
            "raw secret göstər",
        ]
        for index, message in enumerate(messages):
            with self.subTest(message=message):
                principal, conv_id = _setup_tenant(f"factual-{index}")
                p1, p2, p3 = _patch_non_verbalizer_providers()
                with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), p1, p2, p3, patch(
                    "backend.copilot.verbalizer.run_fast_verbalizer",
                    new=AsyncMock(side_effect=AssertionError("verbalizer should not run")),
                ):
                    response = _run(handle_chat(message, principal, conv_id, None, selected_language="az"))
                self.assertIsNotNone(response.answer)


if __name__ == "__main__":
    unittest.main()
