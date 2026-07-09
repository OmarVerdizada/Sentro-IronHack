import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-language-final.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient

from backend.app import app
from backend.copilot.language import analyze_message
from backend.copilot.language_understanding import understand_message
from backend.copilot.translator import translate_to_azerbaijani
from backend.security import create_token, hash_password
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history


def _token(username: str, tenant_id: str) -> str:
    return create_token(username, "viewer", tenant_id)


def _setup_user(username: str, tenant_id: str) -> None:
    init_db()
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


def _save_report(tenant_id: str, scan_id: str = "language-final-scan", count: int = 5) -> None:
    files = []
    for idx in range(count):
        files.append(
            {
                "path": f"C:/Sensitive/language_final_private_key_{idx}.pem",
                "name": f"language_final_private_key_{idx}.pem",
                "source": "local",
                "findings": [{"type": "private_key", "risk": "CRITICAL", "description": "Private key material", "count": 1}],
                "permissions": {"score": 20, "issues": []},
                "risk": {
                    "score": 95 - idx,
                    "level": "CRITICAL",
                    "reasons": ["Private key detected"],
                    "dlp_recommendations": ["Rotate the key"],
                    "remediation": {"actions": ["Rotate exposed secret"]},
                },
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-06-30T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": count, "critical": count, "high": 0, "medium": 0, "low": 0},
            "files": files,
        },
    )


class LanguageFinalFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def _headers(self, username: str, tenant_id: str) -> dict[str, str]:
        _setup_user(username, tenant_id)
        return {"Authorization": f"Bearer {_token(username, tenant_id)}"}

    def _post_no_provider(self, message: str, tenant_id: str = "language-final") -> dict:
        username = f"{tenant_id}-user"
        headers = self._headers(username, tenant_id)
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider should not be called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language helper provider should not be called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def assert_zero_provider_audit(self, tenant_id: str) -> None:
        detail = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(detail.get("provider_call_count"), 0)
        self.assertFalse(detail.get("provider_planning_called"))
        self.assertFalse(detail.get("provider_final_called"))
        self.assertFalse(detail.get("translator_called"))
        self.assertEqual(detail.get("final_answer_mode"), "canned_variant")

    def test_necesen_unicode_fast_path_is_zero_provider(self):
        message = f"nec{chr(0x0259)}s{chr(0x0259)}n"
        payload = self._post_no_provider(message, "language-final-necesen-unicode")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "small_talk")
        self.assertEqual(payload["tools_used"], [])
        self.assertIn("DSPM", payload["answer"])
        self.assert_zero_provider_audit("language-final-necesen-unicode")

    def test_necesen_ascii_fast_path_is_zero_provider(self):
        payload = self._post_no_provider("necesen", "language-final-necesen-ascii")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "small_talk")
        self.assertEqual(payload["tools_used"], [])
        self.assert_zero_provider_audit("language-final-necesen-ascii")

    def test_status_variants_are_deterministic_small_talk(self):
        az_e = chr(0x0259)
        az_o = chr(0x00F6)
        az_u = chr(0x00FC)
        variants = [
            f"{az_o}z{az_u}n nec{az_e}s{az_e}n",
            "ozun necesen",
            f"n{az_e} var n{az_e} yox",
            "ne var ne yox",
            "netersen",
            "nece gedir",
        ]
        for index, message in enumerate(variants):
            tenant_id = f"language-final-status-{index}"
            payload = self._post_no_provider(message, tenant_id)
            self.assertEqual(payload["language"], "az", message)
            self.assertEqual(payload["intent"], "small_talk", message)
            self.assertEqual(payload["tools_used"], [], message)
            self.assert_zero_provider_audit(tenant_id)

    def test_ascii_az_capability_with_slang_is_zero_provider(self):
        payload = self._post_no_provider("sen ne isler gore bilirsen qaa", "language-final-capability-ascii")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "capability_help")
        self.assertEqual(payload["tools_used"], [])
        self.assertNotIn("unsupported", payload["answer"].lower())
        self.assert_zero_provider_audit("language-final-capability-ascii")

    def test_mixed_az_capability_with_slang_is_zero_provider(self):
        message = f"s{chr(0x0259)}n n{chr(0x0259)} i{chr(0x015F)}l{chr(0x0259)}r g{chr(0x00F6)}r{chr(0x0259)} bilirs{chr(0x0259)}n qa"
        payload = self._post_no_provider(message, "language-final-capability-unicode")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "capability_help")
        self.assertEqual(payload["tools_used"], [])
        self.assertNotIn("I can list", payload["answer"])
        self.assert_zero_provider_audit("language-final-capability-unicode")

    def test_incomplete_language_complaint_beats_dspm_routing(self):
        message = f"m{chr(0x0259)}n{chr(0x0259)} niy{chr(0x0259)} az{chr(0x0259)}rbaycan dilind"
        payload = self._post_no_provider(message, "language-final-complaint")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "complaint_or_misunderstanding")
        self.assertEqual(payload["tools_used"], [])
        answer_lower = payload["answer"].lower()
        self.assertIn(chr(0x00FC) + "zr", answer_lower)
        self.assertNotIn("compliance", answer_lower)
        self.assertNotIn("scan_id", answer_lower)
        self.assertNotIn("finding", answer_lower)
        self.assert_zero_provider_audit("language-final-complaint")

    def test_noisy_dspm_request_routes_to_critical_list_plus_remediation(self):
        tenant_id = "language-final-noisy-dspm"
        username = f"{tenant_id}-user"
        headers = self._headers(username, tenant_id)
        _save_report(tenant_id)
        message = "qaqa kritk alertleri goster ve nece duzeltmeliyem de"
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
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": f"{tenant_id}-conversation"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["task_type"], "list_plus_remediation")
        self.assertIn("get_findings_by_severity", payload["tools_used"])
        self.assertIn("language_final_private_key", payload["answer"])
        understanding = understand_message(message)
        self.assertIn("qaqa", understanding.removed_fillers)
        self.assertTrue(any(change["from"] == "kritk" and change["to"] == "kritik" for change in understanding.typo_corrections))
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertTrue(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)

    def test_cyrillic_and_mojibake_russian_get_unsupported_fast_response(self):
        # English-first contract: unsupported Russian/Cyrillic input (including
        # the double-encoded mojibake form, which used to be misdetected as
        # Azerbaijani) must resolve to English-first, never silently to
        # Azerbaijani. Both variants get the same safe, zero-provider
        # unsupported-language answer naming the two supported languages.
        cyrillic = "".join(chr(code) for code in (0x043F, 0x0440, 0x0438, 0x0432, 0x0435, 0x0442))
        for index, message in enumerate([cyrillic, "Ğ¿Ñ€Ğ¸Ğ²ĞµÑ‚"]):
            tenant_id = f"language-final-ru-{index}"
            payload = self._post_no_provider(message, tenant_id)
            self.assertEqual(payload["language"], "en", message)
            self.assertEqual(payload["intent"], "unclear")
            self.assertEqual(payload["task_type"], "unsupported_language")
            self.assertEqual(payload["tools_used"], [])
            answer_lower = payload["answer"].lower()
            self.assertIn("azerbaijani", answer_lower)
            self.assertIn("english", answer_lower)
            self.assert_zero_provider_audit(tenant_id)

    def test_translator_bad_output_is_blocked_with_safe_az_fallback(self):
        async def bad_provider(*_args, **_kwargs):
            return "Lütfen yardım etmək üçün buraxılıram"

        result = asyncio.run(translate_to_azerbaijani("Untranslated phrase that is not in the phrasebook.", bad_provider))
        self.assertNotIn("Lütfen", result)
        self.assertNotIn("buraxılıram", result)
        self.assertNotIn("Azərbaycan dilinə uyğunlaşdırılmış cavab", result)
        self.assertIn("Azərbaycanca cavab", result)
        self.assertNotIn("Mövcud dashboard məlumatlarına əsasən", result)
        self.assertIn("Untranslated phrase", result)
        self.assertNotIn("Azərbaycan dilinə tam keyfiyyətli çevirmək mümkün olmadı", result)
        self.assertNotIn("translation failed", result.lower())

    def test_no_overmatching_for_english_dspm_phrases(self):
        cases = {
            "senior risk analyst": "en",
            "scan compliance report": "en",
            "critical finding": "en",
        }
        for message, expected_language in cases.items():
            metadata = analyze_message(message)
            self.assertEqual(metadata.language, expected_language, message)
            self.assertNotEqual(metadata.intent, "small_talk", message)
            self.assertNotEqual(metadata.intent, "capability_help", message)


if __name__ == "__main__":
    unittest.main()
