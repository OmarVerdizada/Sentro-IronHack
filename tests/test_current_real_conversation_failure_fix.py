from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "current-real-conversation.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.guardrails import clean_language_boilerplate  # noqa: E402
from backend.copilot.intent_router import _severity, normalize_for_route, route_message  # noqa: E402
from backend.copilot.language_validator import validate_response_language  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.skill_renderers import render_teach_dspm  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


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


def _finding(index: int, severity: str, finding_type: str) -> dict:
    prefix = severity.lower()
    return {
        "path": f"C:/RealTranscript/{prefix}_{index:03d}.env",
        "name": f"{prefix}_{index:03d}.env",
        "source": "local",
        "findings": [{"type": finding_type, "risk": severity, "description": finding_type, "count": 1}],
        "permissions": {"score": 8, "issues": ["Shared broadly"]},
        "risk": {
            "score": 100 - (index % 50),
            "level": severity,
            "reasons": [finding_type],
            "remediation": {"actions": ["Restrict access"]},
        },
    }


def _save_real_transcript_scan(tenant_id: str) -> None:
    files: list[dict] = []
    for index in range(1, 73):
        files.append(_finding(index, "CRITICAL", "private_key" if index % 2 else "api_key"))
    for index in range(1, 61):
        files.append(_finding(index, "HIGH", "email"))
    for index in range(1, 42):
        files.append(_finding(index, "MEDIUM", "phone_number"))
    for index in range(1, 20):
        files.append(_finding(index, "LOW", "internal_only"))
    assert len(files) == 192
    save_scan_history(
        tenant_id,
        {
            "scan_id": "current-real-transcript-scan",
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": 192, "critical": 72, "high": 60, "medium": 41, "low": 19},
            "files": files,
        },
    )


class CurrentRealConversationFailureFixTests(unittest.TestCase):
    def assert_latest_zero_provider(self, tenant_id: str) -> None:
        detail = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(detail.get("provider_call_count"), 0, detail)
        self.assertFalse(detail.get("provider_planning_called"), detail)
        self.assertFalse(detail.get("provider_final_called"), detail)
        self.assertFalse(detail.get("translator_called"), detail)

    def test_az_severity_suffixes_route_to_canonical_severity_counts(self):
        suffix_cases = {
            "192 tapıntıdan neçəsi kritikdi": "CRITICAL",
            "onlardan neçəsi kritikdir?": "CRITICAL",
            "kritikdən neçəsi qalıb?": "CRITICAL",
            "kritiklərin sayını ver": "CRITICAL",
            "neçə tapıntı yüksəkdir?": "HIGH",
            "yüksəkdən neçə tapıntı var?": "HIGH",
        }
        for message, severity in suffix_cases.items():
            with self.subTest(message=message):
                self.assertEqual(_severity(normalize_for_route(message)), severity)
                route = route_message(message, {"last_total_count": 192})
                self.assertEqual(route.intent, "count_findings")
                self.assertEqual(route.entities.get("severity"), severity)

    def test_real_transcript_replays_without_count_or_selected_item_regressions(self):
        tenant_id = f"real-transcript-{uuid.uuid4().hex}"
        username = f"{tenant_id}-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        _save_real_transcript_scan(tenant_id)
        conv_id = f"{tenant_id}-conversation"

        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            first = _run(handle_chat("192 tapıntıdan neçəsi kritikdi?", principal, conv_id, None, selected_language="az"))
            self.assertEqual(first.task_type, "severity_count")
            self.assertEqual(first.tools_used, ["structured_count_findings"])
            self.assertIn("72", first.answer or "")
            self.assertNotIn("192 ədəd", first.answer or "")
            self.assert_latest_zero_provider(tenant_id)

            second = _run(handle_chat("onlardan neçəsi kritikdir?", principal, conv_id, None, selected_language="az"))
            self.assertEqual(second.task_type, "severity_count")
            self.assertIn("72", second.answer or "")
            self.assertNotIn("10", second.answer or "")
            self.assert_latest_zero_provider(tenant_id)

            third = _run(handle_chat("bəs 10 ədəd kritik tapıntı var idi sən burda yazmısan 72", principal, conv_id, None, selected_language="az"))
            self.assertEqual(third.task_type, "severity_count")
            self.assertIn("72", third.answer or "")
            self.assert_latest_zero_provider(tenant_id)

            fourth = _run(
                handle_chat(
                    "random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )
            fourth_answer = fourth.answer or ""
            self.assertEqual(fourth.task_type, "list_plus_remediation")
            self.assertEqual(fourth.tools_used, ["get_findings_by_severity"])
            self.assertIn("Addım-addım", fourth_answer)
            self.assertNotIn("2. critical_", fourth_answer)
            for bad in ("reviewy", "reviewnd", "unauthorized giriş", "restrict giriş"):
                self.assertNotIn(bad, fourth_answer.lower())
            self.assert_latest_zero_provider(tenant_id)

            fifth = _run(handle_chat("bəyaqları niyə 10 dedin bəs?", principal, conv_id, None, selected_language="az"))
            fifth_answer = fifth.answer or ""
            self.assertEqual(fifth.intent, "count_conflict_explanation")
            self.assertEqual(fifth.task_type, "count_conflict_explanation")
            self.assertEqual(fifth.tools_used, [])
            self.assertIn("10", fifth_answer)
            self.assertIn("72", fifth_answer)
            self.assertNotIn("critical_", fifth_answer.lower())
            self.assert_latest_zero_provider(tenant_id)

            sixth = _run(handle_chat("nə əlaqə mən belə bir şey etməyini istəmədim axı", principal, conv_id, None, selected_language="az"))
            sixth_answer = sixth.answer or ""
            self.assertEqual(sixth.intent, "complaint_about_wrong_route")
            self.assertEqual(sixth.task_type, "complaint_about_wrong_route")
            self.assertEqual(sixth.tools_used, [])
            self.assertIn("səhv kontekst", sixth_answer.lower())
            self.assertNotIn("critical_", sixth_answer.lower())
            self.assert_latest_zero_provider(tenant_id)

    def test_selected_finding_context_still_requires_explicit_reference(self):
        tenant_id = f"selected-context-{uuid.uuid4().hex}"
        username = f"{tenant_id}-viewer"
        principal = _principal(tenant_id, username)
        _setup_tenant(tenant_id, username)
        _save_real_transcript_scan(tenant_id)
        conv_id = f"{tenant_id}-conversation"

        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            _run(
                handle_chat(
                    "random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal",
                    principal,
                    conv_id,
                    None,
                    selected_language="az",
                )
            )
            explicit = _run(handle_chat("bu tapıntı niyə risklidir?", principal, conv_id, None, selected_language="az"))
            meta = _run(handle_chat("niyə 10 dedin?", principal, conv_id, None, selected_language="az"))

        self.assertEqual(explicit.task_type, "critical_finding_risk_explanation")
        self.assertIn("critical_", (explicit.answer or "").lower())
        self.assertEqual(meta.task_type, "count_conflict_explanation")
        self.assertNotIn("critical_", (meta.answer or "").lower())

    def test_language_corruption_patterns_are_blocked(self):
        az_teaching = render_teach_dspm([{"name": "alpha.env", "findings": [{"type": "private_key"}]}], "az")
        cleaned_as_english = clean_language_boilerplate(az_teaching, "en")
        self.assertNotIn("reviewy", cleaned_as_english.lower())
        self.assertNotIn("reviewnd", cleaned_as_english.lower())
        self.assertIn("yoxlay", cleaned_as_english.lower())

        validation = validate_response_language("Bu cavabda unauthorized giriş və restrict giriş yazılıb.", "az")
        self.assertFalse(validation.ok)
        self.assertTrue(any(v.startswith("mixed_language") for v in validation.violations), validation.violations)


if __name__ == "__main__":
    unittest.main()
