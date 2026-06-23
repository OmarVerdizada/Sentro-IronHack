import os
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


_tmpdir = tempfile.TemporaryDirectory()
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-test.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

try:
    from fastapi.testclient import TestClient  # noqa: E402

    HAS_FASTAPI = True
except ModuleNotFoundError:
    TestClient = None
    HAS_FASTAPI = False

from backend.store import create_tenant, create_user, read_scan_history, save_scan_history  # noqa: E402
from backend.copilot.language import analyze_message, detect_language, is_dspm_question  # noqa: E402

if HAS_FASTAPI:
    from backend.app import app  # noqa: E402
    from backend.copilot.guardrails import FALLBACK_ANSWER  # noqa: E402
    from backend.copilot.llm_client import LLMError  # noqa: E402
    from backend.copilot.schemas import ToolResult  # noqa: E402
    from backend.copilot.session_context import load_session_context  # noqa: E402
    from backend.copilot.tools import tenant_has_scan_data  # noqa: E402
    from backend.security import Principal, create_token, hash_password  # noqa: E402
else:
    app = None
    FALLBACK_ANSWER = "I cannot answer this from available DSPM data."
    LLMError = RuntimeError


def _password_hash() -> str:
    if HAS_FASTAPI:
        return hash_password("Password123")
    return "test-password-hash"


class CopilotMvpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAS_FASTAPI:
            raise unittest.SkipTest("FastAPI dependencies are not installed in this Python environment")
        cls.client = TestClient(app)

    def _token(self, username: str, role: str = "viewer", tenant_id: str = "default") -> str:
        return create_token(username, role, tenant_id)

    def _create_tenant(self, tenant_id: str) -> None:
        try:
            create_tenant(tenant_id, tenant_id)
        except Exception:
            pass

    def _create_user(self, username: str, tenant_id: str, role: str = "viewer") -> None:
        try:
            create_user(username, _password_hash(), role, tenant_id, username)
        except Exception:
            pass

    def _save_report(self, tenant_id: str, scan_id: str, path: str, level: str = "CRITICAL") -> None:
        save_scan_history(
            tenant_id,
            {
                "scan_id": scan_id,
                "timestamp": "2026-06-23T00:00:00+00:00",
                "source": "local",
                "summary": {"total_files": 1, "critical": 1 if level == "CRITICAL" else 0, "high": 0, "medium": 0, "low": 0},
                "files": [
                    {
                        "path": path,
                        "name": path.rsplit("/", 1)[-1],
                        "source": "local",
                        "findings": [{"type": "password", "risk": level, "description": "Password-like secret detected", "count": 1}],
                        "permissions": {"score": 0, "issues": []},
                        "risk": {
                            "score": 95,
                            "level": level,
                            "reasons": ["Password-like secret detected"],
                            "dlp_recommendations": ["Create DLP detection rule for password"],
                            "remediation": {"actions": ["Rotate exposed secret"]},
                        },
                    }
                ],
            },
        )

    def test_copilot_health_endpoint_is_reachable_with_auth(self):
        self._create_user("health-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('health-viewer')}"}
        with patch("backend.copilot.router.check_ollama", return_value=True):
            response = self.client.get("/api/v1/copilot/health", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["storage"], "ok")

    def test_copilot_chat_requires_authentication(self):
        response = self.client.post("/api/v1/copilot/chat", json={"message": "Give me the latest scan summary."})
        self.assertEqual(response.status_code, 401)

    def test_copilot_uses_same_sqlite_scan_storage_as_backend(self):
        self._save_report("default", "storage-align-scan", "default-aligned.txt")
        self.assertTrue(read_scan_history("default", limit=1))
        self.assertTrue(tenant_has_scan_data("default"))

    def test_no_data_state_returns_exact_fallback(self):
        tenant_id = "empty-copilot"
        username = "empty-viewer"
        self._create_tenant(tenant_id)
        self._create_user(username, tenant_id)
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id=tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", side_effect=LLMError("offline")):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Give me the latest scan summary."})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], FALLBACK_ANSWER)
        self.assertEqual(response.json()["sources"], [])

    def test_non_admin_header_tenant_does_not_override_principal_tenant(self):
        self._create_tenant("other-copilot")
        self._create_user("tenant-viewer", "default")
        self._save_report("default", "default-scan", "default.txt")
        self._save_report("other-copilot", "other-scan", "other.txt")
        headers = {
            "Authorization": f"Bearer {self._token('tenant-viewer')}",
            "X-Tenant-ID": "other-copilot",
        }
        with patch("backend.copilot.service.call_ollama", return_value="Grounded answer [file:default.txt]"):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Show critical findings."})
        self.assertEqual(response.status_code, 200)
        paths = [source.get("path") for source in response.json()["sources"]]
        self.assertIn("default.txt", paths)
        self.assertNotIn("other.txt", paths)

    def test_answer_cleanup_keeps_tools_and_sources_structured(self):
        self._create_user("cleanup-viewer", "default")
        self._save_report("default", "cleanup-scan", r"C:\Users\TUF\Desktop\release_secret_data_008.yaml")
        headers = {"Authorization": f"Bearer {self._token('cleanup-viewer')}"}
        noisy_answer = (
            "## Findings\n"
            "There is one critical file at C:\\Users\\TUF\\Desktop\\release_secret_data_008.yaml.\n"
            "Tools: search_findings\n"
            "Sources: C:\\Users\\TUF\\Desktop\\release_secret_data_008.yaml\n"
            "Copilot response generated from available DSPM data."
        )
        with patch("backend.copilot.service.call_ollama", return_value=noisy_answer):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Show critical findings."})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        answer = data["answer"]
        self.assertNotIn("Tools:", answer)
        self.assertNotIn("Sources:", answer)
        self.assertNotIn("C:\\Users\\", answer)
        self.assertNotIn("Copilot response generated", answer)
        self.assertFalse(any(line.startswith("#") for line in answer.splitlines()))
        self.assertEqual(data["tools_used"], ["search_findings", "get_findings_by_severity"])
        self.assertEqual(data["sources"][0]["path"], "release_secret_data_008.yaml")

    def test_english_dspm_query_forces_english_prompt_and_uses_tools(self):
        self._create_user("english-viewer", "default")
        self._save_report("default", "english-scan", r"C:\Data\release_secret_data_008.yaml", "HIGH")
        headers = {"Authorization": f"Bearer {self._token('english-viewer')}"}
        with patch("backend.copilot.service.call_ollama", return_value="5 high-risk files found.\n1. release_secret_data_008.yaml"):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Give me top 5 files"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"].splitlines()[0], "5 high-risk files found.")
        self.assertTrue(response.json()["tools_used"])

    def test_top_critical_alert_routes_to_alert_tool(self):
        self._create_user("alert-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('alert-viewer')}"}
        tool_result = ToolResult(tool_name="get_recent_alerts", content='{"alerts":[{"severity":"CRITICAL"}]}', sources=[])
        with patch("backend.copilot.service.execute_tools", return_value=[tool_result]) as execute_tools, patch("backend.copilot.service.call_ollama", return_value="1 critical alert found."):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Give me top 5 critical alert"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tools_used"], ["get_recent_alerts"])
        self.assertEqual(execute_tools.call_args.args[0].intent, "alert_summary")

    def test_azerbaijani_dspm_query_forces_azerbaijani_prompt_and_uses_tools(self):
        self._create_user("az-viewer", "default")
        self._save_report("default", "az-scan", r"C:\Data\release_secret_data_008.yaml", "HIGH")
        headers = {"Authorization": f"Bearer {self._token('az-viewer')}"}
        with patch("backend.copilot.service.call_ollama", return_value="Ən riskli fayl tapıldı.\n1. release_secret_data_008.yaml"):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Ən yüksək riskli faylları göstər"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("riskli", response.json()["answer"])
        self.assertTrue(response.json()["tools_used"])

    def test_english_capability_question_calls_ollama_without_tools(self):
        self._create_user("help-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('help-viewer')}"}
        with patch("backend.copilot.service.execute_tools") as execute_tools, patch("backend.copilot.service.call_ollama", return_value="I can help you analyze DSPM data in this dashboard."):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "What can u do"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("I can help", response.json()["answer"])
        self.assertEqual(response.json()["tools_used"], [])
        self.assertEqual(response.json()["sources"], [])
        execute_tools.assert_not_called()

    def test_wrong_language_boilerplate_retries_and_cleans(self):
        self._create_user("retry-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('retry-viewer')}"}
        with patch("backend.copilot.service.execute_tools") as execute_tools, patch(
            "backend.copilot.service.call_ollama",
            side_effect=["Tövsiyə: Access-i yoxla.", "Recommended next step: review access."],
        ) as call_ollama:
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "What can you do"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Tövsiyə", response.json()["answer"])
        self.assertEqual(call_ollama.call_count, 2)
        execute_tools.assert_not_called()

    def test_azerbaijani_capability_question_calls_ollama_without_tools(self):
        self._create_user("az-help-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('az-help-viewer')}"}
        with patch("backend.copilot.service.execute_tools") as execute_tools, patch("backend.copilot.service.call_ollama", return_value="Mən bu dashboarddakı DSPM məlumatlarını analiz etməyə kömək edirəm."):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "umumi deyə bilərsən mənə sən nə işlər görə bilərsən?"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("kömək", response.json()["answer"])
        self.assertEqual(response.json()["tools_used"], [])
        self.assertEqual(response.json()["sources"], [])
        execute_tools.assert_not_called()

    def test_small_talk_does_not_reuse_previous_dspm_context(self):
        self._create_user("smalltalk-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('smalltalk-viewer')}"}
        with patch("backend.copilot.service.execute_tools") as execute_tools, patch("backend.copilot.service.call_ollama", return_value="Yaxşıyam, sağ ol."):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "özün necəsən"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "Yaxşıyam, sağ ol.")
        self.assertEqual(response.json()["tools_used"], [])
        self.assertEqual(response.json()["sources"], [])
        execute_tools.assert_not_called()

    def test_complaint_does_not_reuse_previous_dspm_context(self):
        self._create_user("complaint-viewer", "default")
        headers = {"Authorization": f"Bearer {self._token('complaint-viewer')}"}
        with patch("backend.copilot.service.execute_tools") as execute_tools, patch("backend.copilot.service.call_ollama", return_value="Haqlısan, əvvəlki cavab uyğun olmadı. Nəyi yoxlamağımı istəyirsən?"):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "məncə sən dediklərimi yaxşı anlayabilmirsən"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Haqlısan", response.json()["answer"])
        self.assertEqual(response.json()["tools_used"], [])
        self.assertEqual(response.json()["sources"], [])
        execute_tools.assert_not_called()


    def test_english_followup_uses_current_session_context(self):
        tenant_id = "followup-en"
        username = "followup-en-viewer"
        self._create_tenant(tenant_id)
        self._create_user(username, tenant_id)
        self._save_report(tenant_id, "followup-en-scan", r"C:\Sensitive\release_secret_data_008.yaml", "CRITICAL")
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id=tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", return_value="1 critical alert found."):
            first = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Give me critical alerts"})
        self.assertEqual(first.status_code, 200)
        conv_id = first.json()["conversation_id"]
        with patch("backend.copilot.service.execute_tools") as execute_tools:
            second = self.client.post("/api/v1/copilot/chat", headers=headers, json={"conversation_id": conv_id, "message": "what should I do now?"})
        self.assertEqual(second.status_code, 200)
        answer = second.json()["answer"]
        self.assertIn("Based on", answer)
        self.assertIn("Review access", answer)
        self.assertNotIn("What should I use as the context", answer)
        self.assertNotIn("TÃ¶vsiyÉ™", answer)
        self.assertEqual(second.json()["tools_used"], [])
        execute_tools.assert_not_called()

    def test_azerbaijani_followup_uses_current_session_context(self):
        tenant_id = "followup-az"
        username = "followup-az-viewer"
        self._create_tenant(tenant_id)
        self._create_user(username, tenant_id)
        self._save_report(tenant_id, "followup-az-scan", r"C:\Sensitive\release_secret_data_009.yaml", "CRITICAL")
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id=tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", return_value="1 critical alert tapıldı."):
            first = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Critical alertləri göstər"})
        self.assertEqual(first.status_code, 200)
        conv_id = first.json()["conversation_id"]
        az_e = chr(0x0259)
        followup = f"indi n{az_e} etm{az_e}liy{az_e}m?"
        with patch("backend.copilot.service.execute_tools") as execute_tools:
            second = self.client.post("/api/v1/copilot/chat", headers=headers, json={"conversation_id": conv_id, "message": followup})
        self.assertEqual(second.status_code, 200)
        answer = second.json()["answer"]
        self.assertIn("ilk addımlar", answer)
        self.assertIn("access", answer)
        self.assertNotIn("What should I use as the context", answer)
        self.assertNotIn("Recommended next step", answer)
        self.assertEqual(second.json()["tools_used"], [])
        execute_tools.assert_not_called()

    def test_followup_context_does_not_leak_between_conversations(self):
        tenant_id = "followup-isolation"
        username = "followup-isolation-viewer"
        self._create_tenant(tenant_id)
        self._create_user(username, tenant_id)
        self._save_report(tenant_id, "followup-isolation-scan", r"C:\Sensitive\release_secret_data_010.yaml", "CRITICAL")
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id=tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", return_value="1 critical alert found."):
            first = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Give me critical alerts"})
        self.assertEqual(first.status_code, 200)
        second = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "what should I do now?"})
        self.assertEqual(second.status_code, 200)
        self.assertIn("What should I use as the context", second.json()["answer"])

    def test_session_context_is_sanitized(self):
        tenant_id = "context-sanitize"
        username = "context-sanitize-viewer"
        self._create_tenant(tenant_id)
        self._create_user(username, tenant_id)
        self._save_report(tenant_id, "context-sanitize-scan", r"C:\Users\TUF\Desktop\password_dump.txt", "CRITICAL")
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id=tenant_id)}"}
        with patch("backend.copilot.service.call_ollama", return_value=r"1 critical finding found at C:\Users\TUF\Desktop\password_dump.txt."):
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": "Show critical findings"})
        self.assertEqual(response.status_code, 200)
        principal = Principal(username, "viewer", tenant_id)
        context = asyncio.run(load_session_context(principal, response.json()["conversation_id"]))
        context_text = str(context)
        self.assertIsNotNone(context)
        self.assertNotIn(r"C:\Users", context_text)
        self.assertNotIn("password=", context_text.lower())
        self.assertIn("password_dump.txt", context_text)


class CopilotFrontendStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parent.parent
        cls.index = (cls.root / "frontend" / "index.html").read_text(encoding="utf-8")
        cls.app_js = (cls.root / "frontend" / "app.js").read_text(encoding="utf-8")
        cls.css = (cls.root / "frontend" / "styles.css").read_text(encoding="utf-8")

    def test_floating_copilot_widget_elements_exist(self):
        for expected in (
            'id="copilot-widget"',
            'id="copilot-launcher"',
            'id="copilot-popup"',
            'id="copilot-empty"',
            'id="copilot-close-btn"',
            'id="copilot-expand-btn"',
            'id="copilot-messages"',
            'id="copilot-form"',
        ):
            self.assertIn(expected, self.index)
        self.assertIn("<textarea", self.index)
        self.assertIn("<svg", self.index)
        self.assertNotIn('class="copilot-message assistant">\n            Ask about scans', self.index)

    def test_floating_copilot_widget_behaviors_are_wired(self):
        self.assertIn("openCopilotPopup", self.app_js)
        self.assertIn("closeCopilotPopup", self.app_js)
        self.assertIn("toggleCopilotFullscreen", self.app_js)
        self.assertIn("copilotLauncher?.addEventListener", self.app_js)
        self.assertIn("resetCopilotMessages", self.app_js)
        self.assertIn("updateCopilotSendState", self.app_js)
        self.assertIn("requestSubmit", self.app_js)
        self.assertIn("textContent = content", self.app_js)
        self.assertNotIn("formatCopilotMeta(data)", self.app_js)
        self.assertNotIn("Copilot response generated from available DSPM data.", self.app_js)

    def test_floating_copilot_css_exists(self):
        self.assertIn(".copilot-widget", self.css)
        self.assertIn(".copilot-launcher", self.css)
        self.assertIn(".copilot-popup", self.css)
        self.assertIn(".copilot-popup.fullscreen", self.css)
        self.assertIn(".copilot-empty", self.css)
        self.assertIn(".copilot-form textarea", self.css)
        self.assertIn("--cp-bg", self.css)
        self.assertIn("background: #ffffff !important", self.css)
        self.assertIn(":root[data-theme=\"dark\"] .copilot-popup", self.css)
        self.assertIn("width: 100vw !important", self.css)
        self.assertIn("height: 100vh !important", self.css)


class CopilotLanguageTests(unittest.TestCase):
    def test_language_detection_examples(self):
        examples = {
            "Give me top 5 files": "en",
            "five me high risk assets alerts": "en",
            "Ən yüksək riskli və ən son baş vermiş alertləri çıxart": "az",
            "high-risk assetləri göstər": "az",
            "give me high risk assetleri": "en",
            "son scan nəticəsini göstər": "az",
            "Son scanda tapılan critical alertlərin sayın ver": "az",
        }
        for message, expected in examples.items():
            with self.subTest(message=message):
                self.assertEqual(detect_language(message), expected)

    def test_intent_detection_examples(self):
        examples = {
            "What can u do": ("capability_help", False),
            "what can you do": ("capability_help", False),
            "help": ("capability_help", False),
            "umumi deyəbilərsən mənə sən nə işlər görəbilərsən?": ("capability_help", False),
            "sən nə edə bilirsən": ("capability_help", False),
            "nətərsən": ("small_talk", False),
            "necəsən": ("small_talk", False),
            "how are u": ("small_talk", False),
            "özün necəsən": ("small_talk", False),
            "yox e sən de görüm nətərsən": ("small_talk", False),
            "məncə sən dediklərimi yaxşı anlayabilmirsən": ("complaint_or_misunderstanding", False),
            "you are not understanding me": ("complaint_or_misunderstanding", False),
            "wrong answer": ("complaint_or_misunderstanding", False),
            "what should I do now?": ("follow_up", False),
            "compare with previous scan": ("follow_up", False),
            "export this as PDF": ("report_export", False),
            "bunu PDF et": ("report_export", False),
            "Give me top 5 files": ("dspm_query", True),
            "Give me top 5 critical alert": ("dspm_query", True),
            "critical alertlərin sayın ver": ("dspm_query", True),
            "Ən yüksək riskli və ən son baş vermiş alertləri çıxart": ("dspm_query", True),
        }
        for message, (intent, should_use_tools) in examples.items():
            with self.subTest(message=message):
                metadata = analyze_message(message)
                self.assertEqual(metadata.intent, intent)
                self.assertEqual(metadata.should_use_dspm_tools, should_use_tools)

    def test_mixed_command_language_rules(self):
        self.assertEqual(detect_language("give me high risk assetleri"), "en")
        self.assertEqual(detect_language("alertləri show elə"), "az")
        self.assertEqual(detect_language("top 5 faylları ver"), "az")
        self.assertEqual(detect_language("scan summary ver"), "az")

    def test_dspm_question_detection_keeps_security_questions_grounded(self):
        self.assertTrue(is_dspm_question("Give me high-risk assets"))
        self.assertTrue(is_dspm_question("critical findings göstər"))
        self.assertTrue(is_dspm_question("five me high risk assets alerts"))
        self.assertFalse(is_dspm_question("özün nətərsən"))


    def test_real_azerbaijani_smalltalk_detection(self):
        az_e = chr(0x0259)
        self.assertEqual(detect_language(f"n{az_e}t{az_e}rs{az_e}n"), "az")
        self.assertEqual(analyze_message(f"n{az_e}t{az_e}rs{az_e}n").intent, "small_talk")
        self.assertEqual(analyze_message(f"nec{az_e}s{az_e}n").intent, "small_talk")


if __name__ == "__main__":
    unittest.main()
