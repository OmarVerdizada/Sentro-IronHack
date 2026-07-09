from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "language-package.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot import language_service  # noqa: E402
from backend.copilot.intent_router import route_message  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import save_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


SCAN_ID = "language-package-scan"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _file(name: str, severity: str, score: int, finding_type: str) -> dict:
    return {
        "path": f"C:/Language/{name}",
        "name": name,
        "source": "local",
        "findings": [{"type": finding_type, "risk": severity, "count": 1}],
        "risk": {"score": score, "level": severity, "reasons": [finding_type]},
    }


def _fresh(tag: str) -> tuple[Principal, str]:
    tenant_id = f"langpkg-{tag}-{uuid.uuid4().hex[:8]}"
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
        _file("api.env", "CRITICAL", 98, "api_key"),
        _file("payroll.xlsx", "HIGH", 93, "payroll_context"),
        _file("medium.csv", "MEDIUM", 55, "email"),
        _file("low.txt", "LOW", 20, "internal_only"),
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 1, "high": 1, "medium": 1, "low": 1},
            "files": files,
        },
    )
    return _principal(tenant_id, username), f"langpkg-{tag}-{uuid.uuid4().hex}"


def _patch_zero_provider():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
        patch("backend.copilot.service.translate_to_azerbaijani", new=AsyncMock(side_effect=AssertionError("translator called"))),
    )


def _chat(principal: Principal, conv_id: str, message: str, language: str = "az"):
    p1, p2, p3, p4 = _patch_zero_provider()
    with p1, p2, p3, p4:
        return _run(handle_chat(message, principal, conv_id, None, selected_language=language))


def _assert_zero_provider(testcase: unittest.TestCase, principal: Principal) -> dict:
    audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]
    testcase.assertEqual(audit.get("provider_call_count"), 0, audit)
    testcase.assertFalse(audit.get("provider_planning_called"), audit)
    testcase.assertFalse(audit.get("provider_final_called"), audit)
    testcase.assertFalse(audit.get("translator_called"), audit)
    return audit


class LanguagePackageConsolidationTests(unittest.TestCase):
    def test_artifact_answer_under_az_lock_has_no_prefix_or_english_labels(self):
        principal, conv_id = _fresh("artifact")
        artifact = {
            "artifact_id": "artifact-language-package",
            "filename": "dspm_report_20260701113330476340.pdf",
            "type": "pdf",
            "download_url": "/api/v1/copilot/artifacts/artifact-language-package",
            "source_scan_id": SCAN_ID,
        }
        _run(save_session_context(principal, conv_id, {
            "conversation_id": conv_id,
            "tenant_id": principal.tenant_id,
            "user_id": principal.subject,
            "selected_language": "az",
            "latest_artifact": artifact,
        }))

        response = _chat(principal, conv_id, "full link ver", "az")

        self.assertEqual(response.task_type, "artifact_link")
        self.assertNotIn("Azərbaycanca cavab:", response.answer)
        self.assertNotIn("Report artifact is ready", response.answer)
        self.assertNotIn("Download:", response.answer)
        self.assertNotIn("Source scan:", response.answer)
        self.assertIn("PDF hazırdır", response.answer)
        _assert_zero_provider(self, principal)

    def test_resolve_language_selected_language_wins(self):
        self.assertEqual(
            language_service.resolve_language(
                message="please answer in English",
                selected_language="az",
                session_language="en",
                explicit_language="en",
                detected_language="en",
            ),
            "az",
        )

    def test_typo_and_morphology_normalization_supports_active_routes(self):
        self.assertEqual(route_message("saalam").intent, "greeting")
        self.assertEqual(route_message("nələredəbilirsən").intent, "capability")
        self.assertEqual(route_message("yüklüyüm", {"latest_artifact": {"artifact_id": "a"}}).language, "az")
        principal, conv_id = _fresh("morphology")
        response = _chat(principal, conv_id, "hal hazırda neçə əəd medium və low tapıntı var", "az")
        self.assertIn(response.task_type, {"severity_subset_count", "severity_distribution"})
        self.assertIn("MEDIUM", response.answer)
        self.assertIn("LOW", response.answer)
        _assert_zero_provider(self, principal)
        normalized = language_service.normalize_for_intent("kritikdi kritikdir kritikdən yüklüyüm")
        self.assertIn("kritikdi", normalized)
        self.assertIn("yukleyim", normalized)

    def test_native_az_deterministic_routes_do_not_translate(self):
        principal, conv_id = _fresh("native")
        cases = [
            "ilk nəyi düzəldim?",
            "nə dəyişib?",
            "neçə medium və low tapıntı var?",
            "technical remediation ver",
            "full link ver",
            "boş verək",
        ]
        _run(save_session_context(principal, conv_id, {
            "conversation_id": conv_id,
            "tenant_id": principal.tenant_id,
            "user_id": principal.subject,
            "selected_language": "az",
            "latest_artifact": {
                "artifact_id": "artifact-native",
                "filename": "dspm_report_20260701113330476340.pdf",
                "download_url": "/api/v1/copilot/artifacts/artifact-native",
                "source_scan_id": SCAN_ID,
            },
        }))
        _chat(principal, conv_id, "show 1 critical finding", "az")
        for message in cases:
            with self.subTest(message=message):
                response = _chat(principal, conv_id, message, "az")
                self.assertEqual(response.language, "az")
                _assert_zero_provider(self, principal)

    def test_filenames_urls_metrics_are_preserved_by_polish(self):
        text = (
            "Download: /api/v1/copilot/artifacts/id\n"
            "Fayl: dspm_report_20260701113330476340.pdf\n"
            "Metrik: file_level_finding_count\n"
            "Tip: api_key\n"
            "secilmis tapinti ucun melumat gore"
        )
        polished = language_service.polish_azerbaijani(text)
        self.assertIn("/api/v1/copilot/artifacts/id", polished)
        self.assertIn("dspm_report_20260701113330476340.pdf", polished)
        self.assertIn("file_level_finding_count", polished)
        self.assertIn("api_key", polished)
        self.assertIn("seçilmiş", polished)
        self.assertIn("tapıntı", polished)


if __name__ == "__main__":
    unittest.main()
