from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "scan-delta-fix-now.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_user(tag: str) -> tuple[Principal, str]:
    tenant_id = f"delta-fix-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    return _principal(tenant_id, username), f"delta-fix-{tag}-{uuid.uuid4().hex}"


def _file(name: str, severity: str, score: int, finding_type: str) -> dict:
    return {
        "path": f"C:/Delta/{name}",
        "name": name,
        "source": "local",
        "findings": [{"type": finding_type, "risk": severity, "count": 3}],
        "risk": {"score": score, "level": severity, "reasons": [finding_type]},
    }


def _save_one_scan(principal: Principal, scan_id: str = "latest-only") -> None:
    files = [
        _file("c_credential.env", "CRITICAL", 98, "api_key"),
        _file("a_personal.xlsx", "CRITICAL", 98, "email"),
        _file("b_financial.csv", "CRITICAL", 97, "credit_card"),
        _file("d_context.xlsx", "HIGH", 99, "payroll_context"),
        _file("e_secret.txt", "HIGH", 80, "private_key"),
        _file("f_low.txt", "LOW", 100, "internal_only"),
    ]
    save_scan_history(
        principal.tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 3, "high": 2, "medium": 0, "low": 1},
            "files": files,
        },
    )


def _save_two_scans(principal: Principal) -> None:
    previous = [
        _file("legacy_secret.env", "CRITICAL", 95, "private_key"),
        _file("old_high.txt", "HIGH", 80, "api_key"),
        _file("common_medium.csv", "MEDIUM", 50, "email"),
        _file("resolved_low.txt", "LOW", 20, "internal_only"),
    ]
    latest = [
        _file("legacy_secret.env", "CRITICAL", 95, "private_key"),
        _file("new_api.env", "CRITICAL", 98, "api_key"),
        _file("common_medium.csv", "HIGH", 70, "email"),
        _file("new_payroll.xlsx", "MEDIUM", 60, "payroll_context"),
    ]
    save_scan_history(
        principal.tenant_id,
        {
            "scan_id": "previous-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(previous), "critical": 1, "high": 1, "medium": 1, "low": 1},
            "files": previous,
        },
    )
    save_scan_history(
        principal.tenant_id,
        {
            "scan_id": "latest-scan",
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(latest), "critical": 2, "high": 1, "medium": 1, "low": 0},
            "files": latest,
        },
    )


def _patched_chat(principal: Principal, conv_id: str, message: str, language: str = "az"):
    with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
         patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
         patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
        return _run(handle_chat(message, principal, conv_id, None, selected_language=language))


def _payload(principal: Principal, conv_id: str) -> dict:
    context = _run(load_session_context(principal, conv_id)) or {}
    payload = context.get("last_answer_structured_payload")
    assert isinstance(payload, dict), context
    return payload


def _state(principal: Principal, conv_id: str) -> dict:
    context = _run(load_session_context(principal, conv_id)) or {}
    state = context.get("conversation_state_v2")
    assert isinstance(state, dict), context
    return state


def _audit(principal: Principal) -> dict:
    return read_audit_log(principal.tenant_id, limit=1)[0]["detail"]


def _assert_zero_provider(testcase: unittest.TestCase, principal: Principal) -> dict:
    audit = _audit(principal)
    testcase.assertEqual(audit.get("provider_call_count"), 0, audit)
    testcase.assertFalse(audit.get("provider_planning_called"), audit)
    testcase.assertFalse(audit.get("provider_final_called"), audit)
    testcase.assertFalse(audit.get("translator_called"), audit)
    return audit


class ScanDeltaFixNowWorkflowTests(unittest.TestCase):
    def test_scan_delta_no_previous_scan_az(self):
        principal, conv_id = _setup_user("no-prev")
        _save_one_scan(principal, "only-scan")

        response = _patched_chat(principal, conv_id, "son scan əvvəlkindən pisdir?", "az")

        self.assertEqual(response.task_type, "scan_delta")
        self.assertIn("əvvəlki scan tapılmadı", response.answer)
        self.assertIn("only-scan", response.answer)
        self.assertIn("Metrik: file_level_finding_count", response.answer)
        payload = _payload(principal, conv_id)
        self.assertEqual(payload.get("answer_type"), "scan_delta")
        self.assertEqual(payload.get("scan_id"), "only-scan")
        _assert_zero_provider(self, principal)

    def test_scan_delta_with_previous_scan_az(self):
        principal, conv_id = _setup_user("delta-az")
        _save_two_scans(principal)

        response = _patched_chat(principal, conv_id, "nə dəyişib?", "az")

        self.assertEqual(response.task_type, "scan_delta")
        self.assertIn("latest-scan", response.answer)
        self.assertIn("previous-scan", response.answer)
        for line in ("CRITICAL: +1", "HIGH: 0", "MEDIUM: 0", "LOW: -1"):
            self.assertIn(line, response.answer)
        self.assertIn("Yeni tapıntılar: 2", response.answer)
        self.assertIn("Bağlanmış tapıntılar: 2", response.answer)
        self.assertIn("Açıq qalan tapıntılar: 2", response.answer)
        self.assertIn("Nəticə:", response.answer)
        self.assertIn("Metrik: file_level_finding_count", response.answer)
        payload = _payload(principal, conv_id)
        self.assertEqual(payload.get("answer_type"), "scan_delta")
        self.assertEqual(payload.get("metadata", {}).get("latest_scan_id"), "latest-scan")
        self.assertEqual(payload.get("metadata", {}).get("previous_scan_id"), "previous-scan")
        self.assertIn("severity_delta_CRITICAL", payload.get("counts", {}))
        self.assertEqual(_state(principal, conv_id).get("current_topic", {}).get("current_topic"), "scan_comparison")
        _assert_zero_provider(self, principal)

    def test_compare_latest_scan_with_previous_scan_english(self):
        principal, conv_id = _setup_user("delta-en")
        _save_two_scans(principal)

        response = _patched_chat(principal, conv_id, "compare latest scan with previous scan", "en")

        self.assertEqual(response.task_type, "scan_delta")
        self.assertIn("Latest scan compared with previous scan", response.answer)
        self.assertIn("Scans: previous=previous-scan, latest=latest-scan", response.answer)
        self.assertIn("Metric: file_level_finding_count", response.answer)
        _assert_zero_provider(self, principal)

    def test_fix_now_top_5_azerbaijani(self):
        principal, conv_id = _setup_user("fix-az")
        _save_one_scan(principal, "fix-scan")

        response = _patched_chat(principal, conv_id, "ilk nəyi düzəldim?", "az")

        self.assertEqual(response.task_type, "fix_now_top_risks")
        payload = _payload(principal, conv_id)
        items = payload.get("items") or []
        self.assertEqual(len(items), 5)
        self.assertEqual([item.get("name") for item in items[:5]], [
            "c_credential.env",
            "a_personal.xlsx",
            "b_financial.csv",
            "d_context.xlsx",
            "e_secret.txt",
        ])
        self.assertIn("İlk düzəltməli olduğunuz 5 risk", response.answer)
        self.assertIn("İlk addım:", response.answer)
        self.assertIn("Skan: fix-scan", response.answer)
        self.assertIn("Metrik: file_level_finding_count", response.answer)
        self.assertEqual(payload.get("answer_type"), "fix_now_top_risks")
        self.assertEqual(payload.get("metadata", {}).get("ranking_policy"), "severity,risk_score,credential_first,name")
        self.assertEqual(_state(principal, conv_id).get("focus_entity", {}).get("entity_type"), "shown_list")
        _assert_zero_provider(self, principal)

    def test_fix_now_top_5_english(self):
        principal, conv_id = _setup_user("fix-en")
        _save_one_scan(principal, "fix-en-scan")

        response = _patched_chat(principal, conv_id, "what should I fix first?", "en")

        self.assertEqual(response.task_type, "fix_now_top_risks")
        self.assertIn("Fix these 5 risks first", response.answer)
        self.assertIn("First action:", response.answer)
        self.assertIn("Scan: fix-en-scan", response.answer)
        self.assertIn("Metric: file_level_finding_count", response.answer)
        self.assertLessEqual(len(_payload(principal, conv_id).get("items") or []), 5)
        _assert_zero_provider(self, principal)

    def test_ondan_riskiest_after_critical_list_uses_shown_list(self):
        principal, conv_id = _setup_user("shown-list")
        _save_one_scan(principal, "shown-list-scan")
        _patched_chat(principal, conv_id, "show 3 critical findings", "az")

        response = _patched_chat(principal, conv_id, "onlardan ən risklisi hansıdır?", "az")

        self.assertEqual(response.task_type, "riskiest_item")
        payload = _payload(principal, conv_id)
        self.assertEqual(payload.get("answer_type"), "selected_finding_detail")
        self.assertEqual(payload.get("metric", {}).get("name"), "shown_items_count")
        _assert_zero_provider(self, principal)

    def test_followup_after_fix_now_uses_fix_now_shown_list(self):
        principal, conv_id = _setup_user("fix-follow")
        _save_one_scan(principal, "fix-follow-scan")
        first = _patched_chat(principal, conv_id, "ilk nəyi düzəldim?", "az")
        self.assertEqual(first.task_type, "fix_now_top_risks")

        second = _patched_chat(principal, conv_id, "onlardan ən risklisi hansıdır?", "az")

        self.assertEqual(second.task_type, "riskiest_item")
        self.assertIn("c_credential.env", second.answer)
        self.assertNotEqual(second.task_type, "selected_finding_detail")
        _assert_zero_provider(self, principal)

    def test_condense_after_scan_delta_uses_previous_answer(self):
        principal, conv_id = _setup_user("delta-condense")
        _save_two_scans(principal)
        _patched_chat(principal, conv_id, "nə dəyişib?", "az")

        response = _patched_chat(principal, conv_id, "əvvəlki cavabı qısa de", "az")

        self.assertEqual(response.task_type, "condense_previous")
        self.assertIn("Qısaca:", response.answer)
        self.assertEqual(response.tools_used, [])
        _assert_zero_provider(self, principal)

    def test_no_metric_ambiguity_in_delta_or_fix_now(self):
        principal, conv_id = _setup_user("metric")
        _save_two_scans(principal)

        delta = _patched_chat(principal, conv_id, "what changed since last scan?", "en")
        fix = _patched_chat(principal, conv_id, "top 5 fix-now risk göstər", "az")

        combined = f"{delta.answer}\n{fix.answer}"
        self.assertIn("file_level_finding_count", combined)
        self.assertNotIn("raw_detection_count", combined)
        self.assertNotIn("detector hits", combined.lower())
        _assert_zero_provider(self, principal)


if __name__ == "__main__":
    unittest.main()
