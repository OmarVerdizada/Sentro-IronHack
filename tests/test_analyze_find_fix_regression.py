from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-analyze-find-fix.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.guardrails import clean_answer_text  # noqa: E402
from backend.copilot.language import analyze_message  # noqa: E402
from backend.copilot.llm_client import DEFAULT_OPTIONS, OLLAMA_MAX_CONCURRENT, OLLAMA_MODEL, OLLAMA_NUM_PREDICT, OLLAMA_TIMEOUT  # noqa: E402
from backend.copilot.translator import translate_to_azerbaijani  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history  # noqa: E402


def _setup_user(tenant_id: str, username: str | None = None) -> tuple[str, dict[str, str]]:
    init_db()
    user = username or f"{tenant_id}-user"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(user, hash_password("Password123"), "viewer", tenant_id, user)
    except Exception:
        pass
    return user, {"Authorization": f"Bearer {create_token(user, 'viewer', tenant_id)}"}


def _save_critical_scan(tenant_id: str, scan_id: str = "analyze-fix-scan", count: int = 5) -> None:
    files = []
    for index in range(1, count + 1):
        files.append(
            {
                "path": f"C:/Sensitive/analyze_fix_secret_{index:03d}.yaml",
                "name": f"analyze_fix_secret_{index:03d}.yaml",
                "source": "local",
                "findings": [{"type": "private_key", "risk": "CRITICAL", "description": "Private key material", "count": 1}],
                "permissions": {"score": 9, "issues": ["Public link"]},
                "risk": {
                    "score": 90 + index,
                    "level": "CRITICAL",
                    "reasons": ["Private key detected"],
                    "remediation": {"actions": ["Rotate the exposed key"]},
                },
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-07-01T00:00:00+00:00",
            "summary": {"total_files": count, "critical": count, "high": 0, "medium": 0, "low": 0},
            "files": files,
        },
    )


class AnalyzeFindFixRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_with_provider_blocked(self, tenant_id: str, message: str, conversation_id: str | None = None) -> dict:
        _, headers = _setup_user(tenant_id)
        payload = {"message": message}
        if conversation_id:
            payload["conversation_id"] = conversation_id
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _latest_audit(self, tenant_id: str) -> dict:
        events = read_audit_log(tenant_id, limit=1)
        self.assertTrue(events)
        return events[0]["detail"]

    def assert_zero_provider(self, tenant_id: str) -> None:
        audit = self._latest_audit(tenant_id)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_unicode_status_fast_paths_are_zero_provider(self):
        az_e = chr(0x0259)
        variants = [
            f"nec{az_e}s{az_e}n",
            "necesen",
            f"{chr(0x00f6)}z{chr(0x00fc)}n nec{az_e}s{az_e}n",
            "ozun necesen",
            f"n{az_e} var n{az_e} yox",
            "ne var ne yox",
        ]
        for index, message in enumerate(variants):
            tenant_id = f"analyze-status-{index}"
            payload = self._post_with_provider_blocked(tenant_id, message)
            self.assertEqual(payload["language"], "az", message)
            self.assertEqual(payload["intent"], "small_talk", message)
            self.assertEqual(payload["tools_used"], [], message)
            self.assert_zero_provider(tenant_id)

    def test_unicode_capability_and_language_complaint_are_zero_provider(self):
        az_e = chr(0x0259)
        capability = f"s{az_e}n n{az_e} i{chr(0x015f)}l{az_e}r g{chr(0x00f6)}r{az_e} bilirs{az_e}n qa"
        complaint = f"m{az_e}n{az_e} niy{az_e} az{az_e}rbaycan dilind"
        cases = [
            ("analyze-capability-ascii", "sen ne isler gore bilirsen qaa", "capability_help"),
            ("analyze-capability-unicode", capability, "capability_help"),
            ("analyze-language-complaint", complaint, "complaint_or_misunderstanding"),
        ]
        for tenant_id, message, intent in cases:
            payload = self._post_with_provider_blocked(tenant_id, message)
            self.assertEqual(payload["language"], "az", message)
            self.assertEqual(payload["intent"], intent, message)
            self.assertEqual(payload["tools_used"], [], message)
            self.assert_zero_provider(tenant_id)

    def test_noisy_az_dspm_and_followup_remediation_are_deterministic(self):
        tenant_id = "analyze-noisy-dspm"
        _, headers = _setup_user(tenant_id)
        _save_critical_scan(tenant_id, count=4)
        conversation_id = "analyze-noisy-conv"
        planner_json = {
            "intent": "list_plus_remediation",
            "confidence": 0.88,
            "response_language": "az",
            "severity": "CRITICAL",
            "limit": 5,
            "needs_dspm_evidence": True,
            "needs_step_by_step": False,
            "allowed_tools": ["get_findings_by_severity"],
            "renderer": "list_plus_remediation",
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))):
            first = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": "qaqa kritk alertleri goster ve nece duzeltmeliyem de", "conversation_id": conversation_id},
            )
            second = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": "and recommendation", "conversation_id": conversation_id},
            )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        first_payload = first.json()
        second_payload = second.json()
        self.assertEqual(first_payload["task_type"], "list_plus_remediation")
        self.assertIn("get_findings_by_severity", first_payload["tools_used"])
        self.assertIn("analyze_fix_secret_004.yaml", first_payload["answer"])
        self.assertEqual(second_payload["task_type"], "list_plus_remediation")
        self.assertIn("analyze_fix_secret_004.yaml", second_payload["answer"])
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertTrue(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)

    def test_unsupported_cyrillic_is_safe_zero_provider(self):
        cyrillic_hello = "".join(chr(code) for code in (0x043F, 0x0440, 0x0438, 0x0432, 0x0435, 0x0442))
        payload = self._post_with_provider_blocked("analyze-cyrillic", cyrillic_hello)
        self.assertEqual(payload["intent"], "unclear")
        self.assertEqual(payload["task_type"], "unsupported_language")
        self.assertEqual(payload["tools_used"], [])
        self.assertIn("Azerbaijani", payload["answer"])
        self.assertIn("English", payload["answer"])
        self.assert_zero_provider("analyze-cyrillic")

    def test_bad_translator_output_and_think_blocks_are_blocked(self):
        async def bad_provider(*_args, **_kwargs):
            return "Lütfen yardım etmək üçün buraxılıram"

        translated = asyncio.run(translate_to_azerbaijani("Unmapped phrase that needs a safe fallback.", bad_provider))
        self.assertNotIn("Lütfen", translated)
        self.assertNotIn("buraxılıram", translated)
        self.assertNotIn("Azərbaycan dilinə uyğunlaşdırılmış cavab", translated)
        self.assertIn("Azərbaycanca cavab", translated)
        self.assertNotIn("Mövcud dashboard məlumatlarına əsasən", translated)
        self.assertIn("Unmapped phrase", translated)
        self.assertEqual(clean_answer_text("<think>hidden reasoning</think>\nVisible answer."), "Visible answer.")

    def test_no_overmatching_for_english_phrases(self):
        for message in ("senior risk analyst", "scan compliance report", "critical finding"):
            metadata = analyze_message(message)
            self.assertEqual(metadata.language, "en", message)
            self.assertNotEqual(metadata.intent, "small_talk", message)
            self.assertNotEqual(metadata.intent, "capability_help", message)

    def test_deterministic_az_list_does_not_mark_translator_called(self):
        tenant_id = "analyze-az-list-observability"
        _, headers = _setup_user(tenant_id)
        _save_critical_scan(tenant_id, count=3)
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": "mene 3 kritik tapinti goster"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["task_type"], "critical_findings_list")
        self.assertEqual(payload["language"], "az")
        audit = self._latest_audit(tenant_id)
        self.assertEqual(audit.get("final_answer_mode"), "deterministic_list", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_gemma3n_local_profile_is_bounded_no_think(self):
        self.assertEqual(OLLAMA_MODEL, "gemma3n:e4b")
        self.assertEqual(OLLAMA_NUM_PREDICT, 512)
        self.assertEqual(OLLAMA_TIMEOUT, 35)
        self.assertLessEqual(OLLAMA_MAX_CONCURRENT, 1)
        self.assertNotIn("think", DEFAULT_OPTIONS)


if __name__ == "__main__":
    unittest.main()
