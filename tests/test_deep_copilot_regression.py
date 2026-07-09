import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-deep-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.language import analyze_message  # noqa: E402
from backend.copilot.planner import heuristic_plan  # noqa: E402
from backend.copilot.workflow import plan_workflow  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402


class DeepCopilotRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def _token(self, username: str, tenant_id: str = "deep-tenant") -> str:
        return create_token(username, "viewer", tenant_id)

    def _create_tenant_user(self, tenant_id: str, username: str) -> None:
        try:
            create_tenant(tenant_id, tenant_id)
        except Exception:
            pass
        try:
            create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
        except Exception:
            pass

    def _save_scan(self, tenant_id: str, scan_id: str, count: int = 3) -> None:
        files = []
        for idx in range(1, count + 1):
            files.append(
                {
                    "name": f"release_secret_data_{idx:03d}.yaml",
                    "path": f"C:/Sensitive/release_secret_data_{idx:03d}.yaml",
                    "source": "local",
                    "findings": [
                        {
                            "type": "private_key",
                            "risk": "CRITICAL",
                            "description": "Private key material detected",
                            "count": 1,
                        },
                        {
                            "type": "jwt",
                            "risk": "CRITICAL",
                            "description": "JWT token detected",
                            "count": 1,
                        },
                    ],
                    "permissions": {"score": 20, "issues": ["Public link"]},
                    "risk": {
                        "score": 95 - idx,
                        "level": "CRITICAL",
                        "reasons": ["Private key material detected"],
                        "dlp_recommendations": ["Rotate exposed key"],
                        "remediation": {"actions": ["Revoke sharing", "Rotate key"]},
                    },
                }
            )
        save_scan_history(
            tenant_id,
            {
                "scan_id": scan_id,
                "summary": {"total_files": count, "critical_files": count, "high_files": 0},
                "files": files,
            },
        )

    def test_compound_list_risk_remediation_teaching_is_deterministic(self):
        tenant_id = "deep-compound"
        username = "deep-compound-user"
        self._create_tenant_user(tenant_id, username)
        self._save_scan(tenant_id, "deep-compound-scan", 3)
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id)}"}
        message = "Show 3 critical findings, explain why each is risky, and teach me how to fix them step by step."

        planner_json = {
            "intent": "single_finding_step_by_step_remediation",
            "confidence": 0.9,
            "response_language": "en",
            "severity": "CRITICAL",
            "limit": 3,
            "needs_dspm_evidence": True,
            "needs_step_by_step": True,
            "allowed_tools": ["get_findings_by_severity"],
            "renderer": "step_by_step_remediation",
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))) as planner_call, patch("backend.copilot.service.call_ollama") as service_call:
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": message, "selected_language": "en"})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["language"], "en")
        self.assertEqual(data["task_type"], "list_plus_remediation")
        self.assertIn("release_secret_data_001.yaml", data["answer"])
        self.assertIn("Quick explanation:", data["answer"])
        self.assertIn("Step-by-step:", data["answer"])
        self.assertIn("private key", data["answer"].lower())
        self.assertNotIn("<think>", data["answer"])
        planner_call.assert_called_once()
        service_call.assert_not_called()

    def test_azerbaijani_compound_teaching_workflow_is_detected(self):
        message = "Mənə 3 kritik tapıntını göstər, hər birinin riskini izah et və necə düzəltməyi addım-addım öyrət."
        metadata = analyze_message(message)
        plan = heuristic_plan(message, metadata, {})
        workflow = plan_workflow(message, plan.task_type, {})
        self.assertEqual(metadata.language, "az")
        self.assertEqual(plan.requested_limit, 3)
        self.assertIsNotNone(workflow)
        self.assertEqual([step.skill_id for step in workflow.steps], ["sk_critical_findings_list", "sk_teach_dspm"])

    def test_private_key_teaching_is_local_and_bounded(self):
        tenant_id = "deep-teaching"
        username = "deep-teaching-user"
        self._create_tenant_user(tenant_id, username)
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id)}"}
        message = "What does a private key finding mean and how do I fix it step by step?"

        planner_json = {
            "intent": "teaching_request",
            "confidence": 0.86,
            "response_language": "en",
            "needs_dspm_evidence": False,
            "needs_step_by_step": True,
            "allowed_tools": [],
            "renderer": "teaching",
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))) as planner_call, patch("backend.copilot.service.call_ollama") as service_call:
            response = self.client.post("/api/v1/copilot/chat", headers=headers, json={"message": message})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["task_type"], "teaching")
        self.assertIn("Quick explanation:", data["answer"])
        self.assertIn("private_key", data["answer"])
        self.assertIn("Step-by-step:", data["answer"])
        planner_call.assert_called_once()
        service_call.assert_not_called()

    def test_stream_endpoint_returns_named_sse_events(self):
        tenant_id = "deep-stream"
        username = "deep-stream-user"
        self._create_tenant_user(tenant_id, username)
        headers = {"Authorization": f"Bearer {self._token(username, tenant_id)}"}

        with self.client.stream("POST", "/api/v1/copilot/stream", headers=headers, json={"message": "hello"}) as response:
            body = response.read().decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("event: status", body)
        self.assertIn('"stage": "planning"', body)
        self.assertIn("event: token", body)
        self.assertIn("event: done", body)

    def test_feedback_endpoint_matches_frontend(self):
        # The SENTRO frontend keeps the thumbs up/down feedback controls, so
        # the backend must expose the /feedback route they post to.
        with open("frontend/app.js", "r", encoding="utf-8") as handle:
            app_js = handle.read()
        self.assertIn("/api/v1/copilot/feedback", app_js)
        from backend.copilot.router import router

        feedback_paths = [route.path for route in router.routes if route.path.endswith("/feedback")]
        self.assertEqual(feedback_paths, ["/api/v1/copilot/feedback"])

    def test_required_audit_docs_exist(self):
        self.assertTrue(os.path.exists("docs/codex_deep_analysis_and_repair_report.md"))
        self.assertTrue(os.path.exists("docs/copilot_phase3_rag_plan.md"))
        self.assertTrue(os.path.exists("docs/copilot_architecture_readiness.md"))


if __name__ == "__main__":
    unittest.main()
