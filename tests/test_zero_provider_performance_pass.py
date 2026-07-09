from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-zero-provider.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context, save_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


SCAN_ID = "zero-provider-scan-20260703"

BAD_AZ_FRAGMENTS = (
    "Azərbaycanca cavab:",
    "reviewyın",
    "reviewndı",
    "unauthorized giriş",
    "restrict giriş",
)


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"zero-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass

    files: list[dict] = []
    critical_types = ("private_key", "api_key", "password", "credit_card")
    for index, finding_type in enumerate(critical_types, 1):
        files.append(
            {
                "path": f"C:/Zero/Critical/{finding_type}_{index}.txt",
                "name": f"{finding_type}_{index}.txt",
                "source": "local",
                "findings": [{"type": finding_type, "risk": "CRITICAL", "count": 1}],
                "risk": {
                    "score": 100 - index,
                    "level": "CRITICAL",
                    "reasons": [finding_type],
                    "remediation": {"actions": ["Review access"]},
                },
            }
        )
    for index in range(1, 4):
        files.append(
            {
                "path": f"C:/Zero/Medium/medium_{index}.txt",
                "name": f"medium_{index}.txt",
                "source": "local",
                "findings": [{"type": "email", "risk": "MEDIUM", "count": 1}],
                "risk": {"score": 55, "level": "MEDIUM", "reasons": ["email"]},
            }
        )
    for index in range(1, 3):
        files.append(
            {
                "path": f"C:/Zero/Low/low_{index}.txt",
                "name": f"low_{index}.txt",
                "source": "local",
                "findings": [{"type": "internal_only", "risk": "LOW", "count": 1}],
                "risk": {"score": 20, "level": "LOW", "reasons": ["internal_only"]},
            }
        )

    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 4, "high": 0, "medium": 3, "low": 2},
            "files": files,
        },
    )
    principal = _principal(tenant_id, username)
    return principal, f"zero-{tag}-{uuid.uuid4().hex}"


def _patch_providers():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final/translation provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class ZeroProviderPerformancePassTests(unittest.TestCase):
    def _chat(self, principal: Principal, conv_id: str, message: str, language: str = "az"):
        p1, p2, p3 = _patch_providers()
        with p1, p2, p3:
            response = _run(handle_chat(message, principal, conv_id, None, selected_language=language))
        self._assert_zero_provider_budget(principal)
        self._assert_clean_answer(response.answer or "")
        return response

    def _assert_zero_provider_budget(self, principal: Principal) -> dict:
        audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        self.assertEqual(audit.get("language_understanding_mode"), "deterministic", audit)
        return audit

    def _assert_clean_answer(self, answer: str) -> None:
        for fragment in BAD_AZ_FRAGMENTS:
            self.assertNotIn(fragment, answer)

    def _fresh(self, tag: str) -> tuple[Principal, str]:
        return _setup_tenant(tag)

    def test_simple_meta_routes_are_zero_provider(self):
        cases = [
            ("salam", "small_talk"),
            ("necəsən", "small_talk"),
            ("5+5", "simple_arithmetic"),
            ("nələr edəbilirsən?", "capability"),
        ]
        for index, (message, expected_intent) in enumerate(cases):
            with self.subTest(message=message):
                principal, conv_id = self._fresh(f"simple-{index}")
                response = self._chat(principal, conv_id, message)
                if expected_intent == "simple_arithmetic":
                    self.assertEqual(response.answer.strip(), "10")
                else:
                    self.assertIn(expected_intent, {response.intent, response.task_type})

    def test_canonical_count_and_distribution_routes_are_zero_provider(self):
        principal, conv_id = self._fresh("counts")
        count_response = self._chat(principal, conv_id, "hal hazırda sistemdə neçə ədəd tapıntı var")
        self.assertIn("file_level_finding_count", count_response.answer)
        self.assertIn(SCAN_ID, count_response.answer)
        payload = _run(load_session_context(principal, conv_id)).get("last_answer_structured_payload")
        self.assertEqual(payload.get("metric", {}).get("name"), "file_level_finding_count")

        subset_response = self._chat(principal, conv_id, "neçə ədəd medium və low tapıntı var")
        self.assertIn("MEDIUM", subset_response.answer)
        self.assertIn("LOW", subset_response.answer)
        self.assertNotIn("CRITICAL:", subset_response.answer)
        self.assertNotIn("HIGH:", subset_response.answer)
        self.assertIn("severity_distribution_file_level", subset_response.answer)

    def test_finding_list_and_known_finding_followups_are_zero_provider(self):
        principal, conv_id = self._fresh("finding-list")
        list_response = self._chat(principal, conv_id, "show 3 critical findings")
        self.assertIn(list_response.task_type, {"critical_findings", "critical_findings_list"})
        self.assertIn("file_level_finding_count", list_response.answer)
        payload = _run(load_session_context(principal, conv_id)).get("last_answer_structured_payload")
        self.assertEqual(len(payload.get("items") or []), 3)
        self.assertEqual(payload.get("counts", {}).get("shown_count"), 3)

        step_response = self._chat(
            principal,
            conv_id,
            "random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal",
        )
        self.assertIn(step_response.task_type, {"list_plus_remediation", "critical_finding_remediation"})
        self.assertIn(SCAN_ID, step_response.answer)

        riskiest_response = self._chat(principal, conv_id, "onlardan ən risklisi hansıdır?")
        self.assertEqual(riskiest_response.task_type, "riskiest_item")
        self.assertIn("Metrik:", riskiest_response.answer)

        manager_response = self._chat(principal, conv_id, "bu tapıntı üçün manager summary ver")
        self.assertEqual(manager_response.task_type, "manager_summary")
        self.assertIn("Metrik:", manager_response.answer)

        technical_response = self._chat(principal, conv_id, "technical remediation ver")
        self.assertEqual(technical_response.task_type, "technical_remediation")
        self.assertIn("Skan:", technical_response.answer)

    def test_risk_breakdown_previous_answer_and_complaints_are_zero_provider(self):
        principal, conv_id = self._fresh("followups")
        self._chat(principal, conv_id, "hal hazırda sistemdə neçə ədəd tapıntı var")

        breakdown = self._chat(principal, conv_id, "bu 72 kritikdən neçə dənəsi secret-dir?")
        self.assertEqual(breakdown.task_type, "risk_type_breakdown")
        self.assertIn("risk_type_file_count", breakdown.answer)
        self.assertIn(SCAN_ID, breakdown.answer)

        short = self._chat(principal, conv_id, "əvvəlki cavabı qısa de")
        self.assertEqual(short.task_type, "condense_previous")

        conflict = self._chat(principal, conv_id, "why did you say 10 then?")
        self.assertEqual(conflict.task_type, "count_conflict_explanation")
        self.assertIn("file_level_finding_count", conflict.answer)

        language = self._chat(principal, conv_id, "azərbaycan dili seçənəyi var niyə ingilis dilində danışırsan?")
        self.assertEqual(language.task_type, "language_complaint")

        malformed = self._chat(principal, conv_id, "önçük nədir?")
        self.assertEqual(malformed.task_type, "malformed_output_complaint")

    def test_artifact_link_and_cancel_are_zero_provider(self):
        principal, conv_id = self._fresh("artifact")
        artifact = {
            "artifact_id": "artifact-zero-provider",
            "name": "zero-provider-report.pdf",
            "type": "pdf",
            "download_url": "http://127.0.0.1:8000/api/v1/copilot/artifacts/artifact-zero-provider",
            "scan_id": SCAN_ID,
        }
        _run(
            save_session_context(
                principal,
                conv_id,
                {
                    "version": 1,
                    "conversation_id": conv_id,
                    "tenant_id": principal.tenant_id,
                    "user_id": principal.subject,
                    "selected_language": "az",
                    "latest_artifact": artifact,
                    "last_artifact_filter": "CRITICAL",
                    "last_answer_text": "Əvvəlki cavab.",
                },
            )
        )

        link = self._chat(principal, conv_id, "full link ver")
        self.assertEqual(link.task_type, "artifact_link")
        self.assertIn("http://127.0.0.1:8000/api/v1/copilot/artifacts/artifact-zero-provider", link.answer)

        cancel = self._chat(principal, conv_id, "yaxşı bunu boş verək")
        self.assertEqual(cancel.task_type, "cancel_current_topic")


if __name__ == "__main__":
    unittest.main()
