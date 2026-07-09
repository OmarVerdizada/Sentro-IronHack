from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt5-followup.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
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
        {
            "path": f"C:/Prompt5/high_{index}.txt",
            "name": f"high_{index}.txt",
            "source": "local",
            "findings": [{"type": "secret", "risk": "HIGH", "description": "Secret", "count": 1}],
            "risk": {"score": score, "level": "HIGH", "reasons": ["Secret"], "remediation": {"actions": ["Rotate"]}},
        }
        for index, score in enumerate((97, 93, 89), 1)
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": len(files), "medium": 0, "low": 0},
            "files": files,
        },
    )


def _planner_json(intent: str = "single_finding_step_by_step_remediation", selection_mode: str = "random") -> str:
    return json.dumps(
        {
            "intent": intent,
            "confidence": 0.92,
            "response_language": "az",
            "severity": "HIGH",
            "limit": 1,
            "selection_mode": selection_mode,
            "needs_dspm_evidence": True,
            "needs_step_by_step": True,
            "allowed_tools": ["get_findings_by_severity"],
            "renderer": "step_by_step_remediation",
            "provider_final_allowed": False,
        }
    )


def _planner_json_without_severity(intent: str = "random_finding_sample", selection_mode: str = "random") -> str:
    return json.dumps(
        {
            "intent": intent,
            "confidence": 0.9,
            "response_language": "az",
            "limit": 1,
            "selection_mode": selection_mode,
            "needs_dspm_evidence": True,
            "allowed_tools": ["get_findings_by_severity"],
            "provider_final_allowed": False,
        }
    )


class FollowupAnotherOneTests(unittest.TestCase):
    def test_random_high_then_azerbaijani_another_one_returns_different_item(self):
        tenant_id = "prompt5-followup-az"
        username = "prompt5-followup-az-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-followup-az-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            first = _run(
                handle_chat(
                    "random high alert çıxart və nələr etməliyəm step by step başa sal",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )

        first_context = _run(load_session_context(principal, conv_id))
        first_id = first_context["last_shown_items"][0]["id"]
        self.assertEqual(first.task_type, "list_plus_remediation")
        self.assertEqual(len(first_context["last_shown_items"]), 1)
        self.assertEqual(first_context["last_requested_severity"], "HIGH")
        self.assertEqual(first_context["last_requested_limit"], 1)
        self.assertEqual(first_context["last_selection_mode"], "random")

        followup_json = json.dumps(
            {
                "intent": "followup_another_one",
                "confidence": 0.9,
                "response_language": "az",
                "severity": "HIGH",
                "limit": 1,
                "selection_mode": "next_unshown",
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_findings_by_severity"],
                "provider_final_allowed": False,
            }
        )
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=followup_json)), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            second = _run(handle_chat("başqa biri üçün yəni", principal, conv_id, None, selected_language="az"))

        second_context = _run(load_session_context(principal, conv_id))
        second_id = second_context["last_shown_items"][0]["id"]
        self.assertEqual(second.task_type, "severity_findings_list")
        self.assertNotEqual(second_id, first_id)
        self.assertIn(first_id, second_context["avoided_item_ids"])
        self.assertIn(second_id, second_context["avoided_item_ids"])

    def test_negated_limit_random_high_returns_one(self):
        tenant_id = "prompt5-negated-limit"
        username = "prompt5-negated-limit-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-negated-limit-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(
                handle_chat(
                    "10 ədəd high vermə e random 1 ədəd high alert ver və nələr etməliyəm pillə pillə başa sal",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )

        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(response.task_type, "list_plus_remediation")
        self.assertEqual(context["last_requested_limit"], 1)
        self.assertEqual(context["last_requested_severity"], "HIGH")
        self.assertEqual(context["last_selection_mode"], "random")
        self.assertEqual(len(context["last_shown_items"]), 1)

    def test_one_eded_random_uses_previous_severity(self):
        tenant_id = "prompt5-random-context-one"
        username = "prompt5-random-context-one-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-random-context-one-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("random high alert çıxart və nələr etməliyəm step by step başa sal", principal, conv_id, None, selected_language="az"))

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json_without_severity())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("1 ədəd random", principal, conv_id, None, selected_language="az"))

        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(response.task_type, "severity_findings_list")
        self.assertEqual(context["last_requested_severity"], "HIGH")
        self.assertEqual(context["last_requested_limit"], 1)
        self.assertEqual(context["last_selection_mode"], "random")
        self.assertEqual(len(context["last_shown_items"]), 1)

    def test_random_one_eded_uses_previous_severity(self):
        tenant_id = "prompt5-random-context-reverse"
        username = "prompt5-random-context-reverse-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-random-context-reverse-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("random high alert çıxart və nələr etməliyəm step by step başa sal", principal, conv_id, None, selected_language="az"))

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json_without_severity())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("random 1 ədəd", principal, conv_id, None, selected_language="az"))

        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(response.task_type, "severity_findings_list")
        self.assertEqual(context["last_requested_severity"], "HIGH")
        self.assertEqual(context["last_requested_limit"], 1)
        self.assertEqual(context["last_selection_mode"], "random")
        self.assertEqual(len(context["last_shown_items"]), 1)

    def test_english_another_one_returns_different_item_without_final_provider(self):
        tenant_id = "prompt5-followup-en"
        username = "prompt5-followup-en-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-followup-en-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(handle_chat("random high alert çıxart və nələr etməliyəm step by step başa sal", principal, conv_id, None, selected_language="az"))

        first_context = _run(load_session_context(principal, conv_id))
        first_id = first_context["last_shown_items"][0]["id"]
        followup_json = json.dumps(
            {
                "intent": "followup_another_one",
                "confidence": 0.9,
                "response_language": "en",
                "limit": 1,
                "selection_mode": "next_unshown",
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_findings_by_severity"],
                "provider_final_allowed": False,
            }
        )
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=followup_json)), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("another one", principal, conv_id, None, selected_language="en"))

        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(response.task_type, "severity_findings_list")
        self.assertNotEqual(context["last_shown_items"][0]["id"], first_id)
        self.assertEqual(context["last_selection_mode"], "next_unshown")

    def test_next_unshown_exhaustion_does_not_repeat(self):
        tenant_id = "prompt5-followup-exhausted"
        username = "prompt5-followup-exhausted-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-followup-exhausted-{uuid.uuid4().hex}"

        first_context = {
            "version": 1,
            "conversation_id": conv_id,
            "tenant_id": tenant_id,
            "user_id": username,
            "last_requested_severity": "HIGH",
            "last_requested_limit": 1,
            "last_selection_mode": "random",
            "last_task_type": "severity_findings_list",
            "last_shown_items": [{"id": "high_3.txt", "name": "high_3.txt", "severity": "HIGH"}],
            "avoided_item_ids": ["high_1.txt", "high_2.txt", "high_3.txt"],
            "last_language": "az",
            "user_language": "az",
            "answer_language": "az",
            "response_language": "az",
            "language_preference": "az",
            "last_active": "2026-07-02T00:00:00+00:00",
            "updated_at": "2026-07-02T00:00:00+00:00",
        }
        from backend.copilot.session_context import save_session_context

        _run(save_session_context(principal, conv_id, first_context))
        followup_json = json.dumps(
            {
                "intent": "followup_another_one",
                "confidence": 0.9,
                "response_language": "az",
                "limit": 1,
                "selection_mode": "next_unshown",
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_findings_by_severity"],
                "provider_final_allowed": False,
            }
        )
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=followup_json)), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("başqa biri üçün yəni", principal, conv_id, None, selected_language="az"))

        self.assertIn("qalmayıb", response.answer)
        context = _run(load_session_context(principal, conv_id))
        self.assertEqual(context["avoided_item_ids"], ["high_1.txt", "high_2.txt", "high_3.txt"])

    def test_no_context_for_another_one_asks_clarification(self):
        tenant_id = "prompt5-followup-empty"
        username = "prompt5-followup-empty-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        conv_id = f"prompt5-followup-empty-{uuid.uuid4().hex}"

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner should not be needed"))), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = _run(handle_chat("başqa biri", principal, conv_id, None, selected_language="az"))

        self.assertEqual(response.task_type, "clarification")
        self.assertIn("Hansı severity", response.answer)
        self.assertNotIn("high_1.txt", response.answer)


if __name__ == "__main__":
    unittest.main()
