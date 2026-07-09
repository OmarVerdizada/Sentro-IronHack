from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt7-validator.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.language_validator import (  # noqa: E402
    ensure_final_response_language,
    polish_azerbaijani_prose,
    validate_response_language,
)
from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402

_ASCII_AZ_BAD = ("secilmis", "istifade", "gore", "eded", "tapinti", "melumat", "sualini", "yazin")
_FORBIDDEN_PREFIXES = (
    "mövcud dashboard məlumatlarına əsasən",
    "dspm dashboardına əsasən",
    "according to the dspm dashboard",
)
_RAW_SECRET = "sk-live_ABCDEF0123456789abcdef"


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id, username):
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup(tenant_id, username):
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
            "path": f"C:/Prompt7/high_{i}.env",
            "name": f"high_{i}.env",
            "source": "local",
            "findings": [{"type": "api_key", "risk": "HIGH", "description": "API key", "count": 1}],
            "risk": {"score": s, "level": "HIGH", "reasons": ["API key"], "remediation": {"actions": ["Rotate"]}},
        }
        for i, s in enumerate((96, 92, 88), 1)
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": len(files), "medium": 0, "low": 0},
            "files": files,
        },
    )


def _planner_json(**overrides):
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


class Prompt7LanguageLockValidatorTests(unittest.TestCase):
    def test_az_lock_rejects_english_paragraph(self):
        english = "High-risk findings require immediate attention. Review the details and remediate."
        result = validate_response_language(english, "az")
        self.assertFalse(result.ok)
        enforced = ensure_final_response_language(english, "az")
        self.assertNotIn("High-risk findings require", enforced)
        # Azerbaijani fallback present, no leftover English paragraph.
        self.assertTrue(any(ch in enforced for ch in "əıöüçşğ"))

    def test_ascii_az_polish(self):
        text = "Secilmis finding kontekstini bu cavabda istifade etmirem. Count sualini yazin."
        out = polish_azerbaijani_prose(text)
        for good in ("Seçilmiş", "istifadə", "sualını", "yazın"):
            self.assertIn(good, out)
        for bad in ("Secilmis", "istifade", "sualini", "yazin"):
            self.assertNotIn(bad, out)

    def test_technical_tokens_allowed(self):
        text = (
            "Seçilmiş tapıntı üçün API key, JWT, IBAN, PCI, DLP, risk score, finding, scan "
            "və HIGH ciddilik dərəcəsi mövcuddur."
        )
        result = validate_response_language(text, "az")
        self.assertTrue(result.ok, result.violations)
        self.assertEqual(ensure_final_response_language(text, "az"), text)

    def test_no_fake_dashboard_prefix_in_fallback(self):
        fallback = ensure_final_response_language(
            "High-risk findings require immediate attention.", "az"
        )
        lowered = fallback.lower()
        for prefix in _FORBIDDEN_PREFIXES:
            self.assertNotIn(prefix, lowered)

    def test_final_validator_after_step_by_step_remediation(self):
        tenant_id = "prompt7-validator-e2e"
        username = "prompt7-validator-e2e-viewer"
        principal = _principal(tenant_id, username)
        _setup(tenant_id, username)
        conv_id = f"prompt7-validator-{uuid.uuid4().hex}"
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=_planner_json())), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("lang provider called"))):
            response = _run(
                handle_chat(
                    "random high alert çıxart və nələr etməliyəm step by step başa sal",
                    principal, conv_id, None, selected_language="az",
                )
            )
        answer = response.answer or ""
        self.assertEqual(response.language, "az")
        self.assertTrue(validate_response_language(answer, "az").ok)
        for bad in _ASCII_AZ_BAD:
            self.assertNotIn(bad, answer.lower())
        self.assertIn("Addım-addım", answer)
        self.assertNotIn(_RAW_SECRET, answer)


if __name__ == "__main__":
    unittest.main()
