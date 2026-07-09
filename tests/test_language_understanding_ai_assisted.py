import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-test.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

try:
    from fastapi.testclient import TestClient

    HAS_FASTAPI = True
except ModuleNotFoundError:
    TestClient = None
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from backend.app import app
    from backend.security import create_token, hash_password
    from backend.store import create_tenant, create_user, read_audit_log, save_scan_history

from backend.copilot.az_vocabulary import az_quality_failed
from backend.copilot.language import analyze_message
from backend.copilot.planner import heuristic_plan
from backend.copilot.translator import translate_to_azerbaijani
from backend.copilot.language_understanding import understand_message, understand_message_async


def _password_hash() -> str:
    if HAS_FASTAPI:
        return hash_password("Password123")
    return "test-password-hash"


def _token(username: str, tenant_id: str) -> str:
    if not HAS_FASTAPI:
        return "mock-token"
    return create_token(username, "viewer", tenant_id)


def _setup_user(username: str, tenant_id: str) -> None:
    if not HAS_FASTAPI:
        return
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, _password_hash(), "viewer", tenant_id, username)
    except Exception:
        pass


def _save_report(tenant_id: str, scan_id: str, count: int = 5) -> None:
    files = []
    for idx in range(count):
        name = f"release_secret_data_{idx:03d}.yaml"
        files.append(
            {
                "path": f"C:/Sensitive/{name}",
                "name": name,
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
            "timestamp": "2026-06-23T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": count, "critical": count, "high": 0, "medium": 0, "low": 0},
            "files": files,
        },
    )


@unittest.skipUnless(HAS_FASTAPI, "FastAPI dependencies are not installed")
class LanguageUnderstandingAiAssistedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_ascii_azerbaijani_capability_with_slang(self):
        result = understand_message("sen ne isler gore bilirsen qaa")

        self.assertEqual(result.detected_language, "az")
        self.assertEqual(result.best_intent, "capability")
        self.assertFalse(result.needs_dspm_evidence)
        self.assertIn("qaa", result.removed_fillers)
        self.assertTrue(any("s\u0259n n\u0259 i\u015fl\u0259r g\u00f6r\u0259 bilirs\u0259n" in item for item in result.canonical_text_candidates))

        username = "lu-capability-ascii"
        tenant_id = "lu-capability-ascii"
        _setup_user(username, tenant_id)
        headers = {"Authorization": f"Bearer {_token(username, tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "sen ne isler gore bilirsen qaa"})

        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["intent"], "capability_help")
        self.assertEqual(payload["tools_used"], [])
        self.assertNotIn("unsupported", payload["answer"].lower())
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0)
        self.assertEqual(audit.get("language_understanding_mode"), "deterministic")

    def test_mixed_azerbaijani_capability_with_slang_answers_az(self):
        message = "s\u0259n n\u0259 i\u015fl\u0259r g\u00f6r\u0259 bilirs\u0259n qa"
        result = understand_message(message)
        self.assertEqual(result.detected_language, "az")
        self.assertEqual(result.best_intent, "capability")

        username = "lu-capability-unicode"
        tenant_id = "lu-capability-unicode"
        _setup_user(username, tenant_id)
        headers = {"Authorization": f"Bearer {_token(username, tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": message})

        payload = response.json()
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["tools_used"], [])
        self.assertIn("DSPM", payload["answer"])
        self.assertNotIn("I can help", payload["answer"])

    def test_incomplete_language_complaint_does_not_use_latest_evidence(self):
        message = "m\u0259n\u0259 niy\u0259 az\u0259rbaycan dilind"
        result = understand_message(message)
        self.assertEqual(result.detected_language, "az")
        self.assertIn(result.best_intent, {"language_preference", "language_complaint"})
        self.assertFalse(result.needs_dspm_evidence)

        username = "lu-lang-pref"
        tenant_id = "lu-lang-pref"
        _setup_user(username, tenant_id)
        _save_report(tenant_id, "scan-should-not-appear", count=3)
        headers = {"Authorization": f"Bearer {_token(username, tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("provider should not be called"))):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": message})

        payload = response.json()
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["tools_used"], [])
        self.assertNotIn("scan-should-not-appear", payload["answer"])
        self.assertNotIn("GDPR", payload["answer"])
        audit = read_audit_log(tenant_id, limit=1)[0]["detail"]
        self.assertEqual(audit.get("provider_call_count"), 0)

    def test_ascii_azerbaijani_dspm_request_routes_to_critical_list(self):
        message = "mene 3 kritik tapinti goster"
        result = understand_message(message)
        metadata = analyze_message(message)
        plan = heuristic_plan(message, metadata, {})

        self.assertEqual(result.detected_language, "az")
        self.assertEqual(result.best_intent, "findings_list")
        self.assertTrue(result.needs_dspm_evidence)
        self.assertEqual(plan.task_type, "critical_findings_list")
        self.assertEqual(plan.requested_limit, 3)

    def test_typo_tolerant_dspm_plus_remediation(self):
        message = "qaqa kritk alertleri goster ve nece duzeltmeliyem de"
        result = understand_message(message)
        metadata = analyze_message(message)
        plan = heuristic_plan(message, metadata, {})

        self.assertEqual(result.detected_language, "az")
        self.assertEqual(result.best_intent, "list_plus_remediation")
        self.assertIn("qaqa", result.removed_fillers)
        self.assertTrue(any(item["from"] == "kritk" and item["to"] == "kritik" for item in result.typo_corrections))
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertTrue(plan.requires_evidence)

    def test_previous_answer_clarification_ascii_no_tools(self):
        result = understand_message("bu ne demekdi")
        metadata = analyze_message("bu ne demekdi")
        plan = heuristic_plan("bu ne demekdi", metadata, {})

        self.assertIn(result.best_intent, {"previous_answer_clarification", "language_complaint"})
        self.assertFalse(result.needs_dspm_evidence)
        self.assertEqual(plan.task_type, "complaint")
        self.assertFalse(plan.requires_evidence)

    def test_english_capability_still_works(self):
        result = understand_message("what can you do?")
        self.assertEqual(result.detected_language, "en")
        self.assertEqual(result.best_intent, "capability")
        self.assertFalse(result.needs_dspm_evidence)

        username = "lu-english-capability"
        tenant_id = "lu-english-capability"
        _setup_user(username, tenant_id)
        headers = {"Authorization": f"Bearer {_token(username, tenant_id)}"}
        response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "what can you do?", "selected_language": "en"})
        payload = response.json()
        self.assertEqual(payload["language"], "en")
        self.assertEqual(payload["tools_used"], [])
        self.assertNotIn("M\u0259n", payload["answer"])

    def test_no_overmatching_english_inputs(self):
        self.assertNotEqual(understand_message("senior risk analyst").detected_language, "az")
        self.assertNotEqual(understand_message("scan compliance report").detected_language, "az")
        self.assertEqual(understand_message("critical finding").detected_language, "en")

    def test_helper_fallback_json_is_structured_and_private(self):
        helper_payload = {
            "language": "az",
            "canonical_text": "kritik tap\u0131nt\u0131lar\u0131 g\u00f6st\u0259r",
            "intent": "findings_list",
            "needs_dspm_evidence": True,
            "response_language": "az",
            "confidence": 0.82,
        }

        async def fake_helper(message):
            return helper_payload

        with patch("backend.copilot.language_understanding.classify_with_ai_helper", new=fake_helper):
            result = self.loop_run(understand_message_async("xzy tapnt pls"))

        self.assertEqual(result.best_intent, "findings_list")
        self.assertEqual(result.detected_language, "az")
        self.assertEqual(result.notes, ["ai_helper_used"])
        self.assertNotIn("reason", result.model_dump())

    def test_broken_az_translation_blocked(self):
        async def bad_provider(*args, **kwargs):
            return "L\u00fctfen yard\u0131m etm\u0259k \u00fc\u00e7\u00fcn burax\u0131l\u0131ram"

        answer = self.loop_run(translate_to_azerbaijani("I can help with critical findings.", provider=bad_provider))
        self.assertNotIn("L\u00fctfen", answer)
        self.assertNotIn("burax\u0131l\u0131ram", answer)
        self.assertNotIn("translation failed", answer.lower())
        self.assertIn("Azərbaycanca cavab", answer)
        self.assertNotIn("Mövcud dashboard məlumatlarına əsasən", answer)
        self.assertIn("critical findings", answer)

    def test_russian_greeting_safe_handling(self):
        message = "\u043f\u0440\u0438\u0432\u0435\u0442"
        result = understand_message(message)
        metadata = analyze_message(message)
        plan = heuristic_plan(message, metadata, {})

        self.assertEqual(result.detected_language, "ru")
        self.assertFalse(result.needs_dspm_evidence)
        self.assertFalse(plan.requires_evidence)

    @staticmethod
    def loop_run(coro):
        import asyncio

        return asyncio.run(coro)
