from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-p4d-structured.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot import provider_health  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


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


def _setup_scan(tenant_id: str) -> None:
    files = [
        {
            "path": "C:/DSPM/medium_contract.txt",
            "name": "medium_contract.txt",
            "source": "local",
            "findings": [
                {"type": "confidential_keyword", "risk": "MEDIUM", "description": "contract marker", "count": 1},
                {"type": "email", "risk": "MEDIUM", "description": "email", "count": 1},
            ],
            "risk": {"score": 62.0, "level": "MEDIUM", "reasons": ["confidential_keyword", "email"]},
        },
        {
            "path": "C:/DSPM/high_payroll.txt",
            "name": "high_payroll.txt",
            "source": "local",
            "findings": [
                {"type": "payroll_context", "risk": "HIGH", "description": "payroll", "count": 1},
            ],
            "risk": {"score": 84.0, "level": "HIGH", "reasons": ["payroll_context"]},
        },
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": "p4d-structured-scan",
            "timestamp": "2026-07-07T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": 1, "medium": 1, "low": 0},
            "files": files,
        },
    )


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


class P4DStructuredRouteProtectionTests(unittest.TestCase):
    def setUp(self) -> None:
        provider_health.reset()
        provider_health.record_success()

    def tearDown(self) -> None:
        provider_health.reset()

    def test_selected_finding_remediation_stays_structured_and_skips_verbalizer(self):
        tenant_id = f"p4d-remediation-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)
        conversation_id = f"{tenant_id}-conversation"

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=AssertionError("controlled verbalizer called for structured route"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            first = _run(handle_chat("medium bir risk haqqinda melumat ver", principal, conversation_id, None, selected_language="az"))
            second = _run(handle_chat("ne etmeliyem step by step basa sal", principal, conversation_id, None, selected_language="az"))

        self.assertIn("medium_contract.txt", first.answer)
        self.assertIn("medium_contract.txt", second.answer)
        self.assertTrue(any(term in second.answer.lower() for term in ("add", "step", "remediation", "tovsiy", "yoxla")))
        metadata = second.metadata or {}
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("structured_renderer_used"), True, metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertEqual(metadata.get("brainmap_evidence_required"), True, metadata)
        self.assertIn(metadata.get("brainmap_situation_family"), {"PROFESSIONAL_WORKFLOW", "TASK_FRAME"}, metadata)

    def test_factual_high_count_stays_evidence_route_and_preserves_metric(self):
        tenant_id = f"p4d-count-{uuid.uuid4().hex[:8]}"
        principal = _principal(tenant_id)
        _setup_scan(tenant_id)

        with _default_verbalizer_env(), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=AsyncMock(side_effect=AssertionError("controlled verbalizer called for factual route"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("sistemde nece high tapinti var?", principal, f"{tenant_id}-conversation", None, selected_language="az"))

        metadata = response.metadata or {}
        self.assertEqual(metadata.get("brainmap_situation_family"), "DSPM_FACTUAL", metadata)
        self.assertEqual(metadata.get("brainmap_evidence_required"), True, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_allowed"), False, metadata)
        self.assertEqual(metadata.get("controlled_verbalizer_called"), False, metadata)
        self.assertEqual(metadata.get("provider_final_called"), False, metadata)
        self.assertEqual(metadata.get("brainmap_metric_name"), "file_level_finding_count", metadata)
        self.assertIn("1", response.answer)
        self.assertIn("Metrik", response.answer)


if __name__ == "__main__":
    unittest.main()
