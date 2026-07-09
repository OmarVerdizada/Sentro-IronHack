from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt6.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402

_ASCII_AZ_BAD_TOKENS = ("gore", "eded", "tapinti", "istifade", "secilmis")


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
    high_files = [
        {
            "path": f"C:/Prompt6/high_{index}.txt",
            "name": f"high_{index}.env",
            "source": "local",
            "findings": [{"type": "api_key", "risk": "HIGH", "description": "API key", "count": 1}],
            "risk": {"score": score, "level": "HIGH", "reasons": ["API key"], "remediation": {"actions": ["Rotate"]}},
        }
        for index, score in enumerate((97, 93, 89), 1)
    ]
    critical_files = [
        {
            "path": f"C:/Prompt6/crit_{index}.txt",
            "name": f"crit_{index}.txt",
            "source": "local",
            "findings": [{"type": "credit_card", "risk": "CRITICAL", "description": "PAN", "count": 1}],
            "risk": {"score": score, "level": "CRITICAL", "reasons": ["PAN"], "remediation": {"actions": ["Mask"]}},
        }
        for index, score in enumerate((99, 98, 97), 1)
    ]
    medium_files = [
        {
            "path": f"C:/Prompt6/med_{index}.txt",
            "name": f"med_{index}.txt",
            "source": "local",
            "findings": [{"type": "email", "risk": "MEDIUM", "description": "Email", "count": 1}],
            "risk": {"score": score, "level": "MEDIUM", "reasons": ["Email"], "remediation": {"actions": ["Mask"]}},
        }
        for index, score in enumerate((55, 52), 1)
    ]
    files = high_files + critical_files + medium_files
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {
                "total_files": len(files),
                "critical": len(critical_files),
                "high": len(high_files),
                "medium": len(medium_files),
                "low": 0,
            },
            "files": files,
        },
    )


def _planner_json(**overrides) -> str:
    data = {
        "intent": "single_finding_step_by_step_remediation",
        "confidence": 0.92,
        "response_language": "az",
        "severity": "HIGH",
        "limit": 1,
        "selection_mode": "random",
        "needs_dspm_evidence": True,
        "needs_step_by_step": True,
        "allowed_tools": ["get_findings_by_severity"],
        "renderer": "step_by_step_remediation",
        "provider_final_allowed": False,
    }
    data.update(overrides)
    return json.dumps(data)


def _no_final_provider():
    """Patch context: planner mocked, final/language providers must not be called."""
    return (
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class Prompt6SelectedFindingTeachingTests(unittest.TestCase):
    def test_random_high_step_by_step_returns_single_finding_teaching(self):
        tenant_id = "prompt6-random"
        username = "prompt6-random-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt6-random-{uuid.uuid4().hex}"

        final_patch, lang_patch = _no_final_provider()
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), final_patch, lang_patch:
            response = _run(
                handle_chat(
                    "random high alert çıxart və nələr etməliyəm step by step başa sal",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )

        self.assertEqual(response.task_type, "list_plus_remediation")
        answer = response.answer or ""
        self.assertIn("Addım-addım", answer)
        self.assertIn("Yoxlama siyahısı", answer)
        self.assertIn("Niyə vacibdir", answer)
        # Credential finding -> rotation guidance present.
        self.assertTrue("rotate" in answer.lower() or "revoke" in answer.lower())

        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(len(context["last_shown_items"]), 1)
        # Not a 10-result list: only one numbered finding header line.
        self.assertNotIn("2. high_", answer)

    def test_pille_pille_azerbaijani_step_by_step(self):
        tenant_id = "prompt6-pille"
        username = "prompt6-pille-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt6-pille-{uuid.uuid4().hex}"

        final_patch, lang_patch = _no_final_provider()
        with patch(
            "backend.copilot.planner.call_ollama",
            new=AsyncMock(return_value=_planner_json(selection_mode="top")),
        ), final_patch, lang_patch:
            response = _run(
                handle_chat(
                    "deyirəm ki 1 ədəd high alert üçün nə etməliyəm başa sal pillə pillə",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )

        answer = response.answer or ""
        self.assertEqual(response.task_type, "list_plus_remediation")
        self.assertIn("Addım-addım", answer)
        for token in _ASCII_AZ_BAD_TOKENS:
            self.assertNotIn(token, answer.lower(), f"ASCII-AZ token leaked: {token}")

    def test_non_step_list_stays_concise(self):
        tenant_id = "prompt6-list"
        username = "prompt6-list-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt6-list-{uuid.uuid4().hex}"

        list_json = json.dumps(
            {
                "intent": "critical_findings_list",
                "confidence": 0.9,
                "response_language": "en",
                "severity": "CRITICAL",
                "limit": 3,
                "needs_dspm_evidence": True,
                "needs_step_by_step": False,
                "allowed_tools": ["get_findings_by_severity"],
                "provider_final_allowed": False,
            }
        )
        final_patch, lang_patch = _no_final_provider()
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=list_json)), final_patch, lang_patch:
            response = _run(handle_chat("show 3 critical findings", principal, conv_id, None, selected_language="en"))

        answer = response.answer or ""
        # No huge step-by-step remediation for a plain list request.
        self.assertNotIn("Checklist:", answer)
        self.assertNotIn("Step by step:", answer)
        context = _run(load_session_context(principal, conv_id))
        self.assertGreaterEqual(len(context.get("last_shown_items") or []), 1)

    def test_count_route_unchanged_no_remediation(self):
        tenant_id = "prompt6-count"
        username = "prompt6-count-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt6-count-{uuid.uuid4().hex}"

        count_json = json.dumps(
            {
                "intent": "count_findings",
                "confidence": 0.9,
                "response_language": "az",
                "severity": "MEDIUM",
                "needs_dspm_evidence": True,
                "needs_step_by_step": False,
                "allowed_tools": ["count_findings"],
                "provider_final_allowed": False,
            }
        )
        final_patch, lang_patch = _no_final_provider()
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=count_json)), final_patch, lang_patch:
            response = _run(handle_chat("neçə ədəd medium tapıntı var?", principal, conv_id, None, selected_language="az"))

        answer = response.answer or ""
        self.assertNotIn("Addım-addım", answer)
        self.assertNotIn("Yoxlama siyahısı", answer)
        self.assertNotIn("Checklist:", answer)


if __name__ == "__main__":
    unittest.main()
