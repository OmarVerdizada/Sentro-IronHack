from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-dashboard-copilot-reliability.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, init_db, read_audit_log, save_scan_history  # noqa: E402


AZ_E = chr(0x0259)
AZ_I_DOTLESS = chr(0x0131)
AZ_C = chr(0x00E7)
AZ_U = chr(0x00FC)
AZ_O = chr(0x00F6)
AZ_S = chr(0x015F)


def _setup_user(tenant_id: str, username: str | None = None) -> tuple[str, dict[str, str]]:
    init_db()
    user = username or f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(user, hash_password("Password123"), "viewer", tenant_id, user)
    except Exception:
        pass
    return user, {"Authorization": f"Bearer {create_token(user, 'viewer', tenant_id)}"}


def _medium_file(index: int) -> dict:
    risk_type = "pii" if index % 2 else "internal_share"
    return {
        "path": f"C:/Dashboard/medium_project_{index:03d}.txt",
        "name": f"medium_project_{index:03d}.txt",
        "source": "local",
        "findings": [
            {
                "type": risk_type,
                "risk": "MEDIUM",
                "description": f"Dashboard MEDIUM finding {index}",
                "count": 1,
            }
        ],
        "permissions": {"score": 4 + index % 3, "issues": ["Broad read access"]},
        "risk": {
            "score": 40 + index,
            "level": "MEDIUM",
            "reasons": [f"{risk_type} exposure"],
            "remediation": {"actions": ["Restrict access to the owning team"]},
        },
    }


def _critical_file() -> dict:
    return {
        "path": "C:/Dashboard/project_plan_training_001.docx",
        "name": "project_plan_training_001.docx",
        "source": "local",
        "findings": [{"type": "private_key", "risk": "CRITICAL", "description": "Private key", "count": 1}],
        "risk": {"score": 95, "level": "CRITICAL", "reasons": ["Private key"], "remediation": {"actions": ["Rotate key"]}},
    }


def _save_dashboard_scan(tenant_id: str) -> None:
    medium_files = [_medium_file(index) for index in range(1, 14)]
    files = [_critical_file(), *medium_files]
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-latest-scan",
            "timestamp": "2026-07-01T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 1, "high": 0, "medium": 13, "low": 0},
            "files": files,
        },
    )


class DashboardCopilotReliabilityRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_no_provider(self, tenant_id: str, message: str, conversation_id: str = "dashboard-reliability-conv") -> dict:
        _, headers = _setup_user(tenant_id)
        _save_dashboard_scan(tenant_id)
        with patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("service provider called"))), \
             patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
             patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
            response = self.client.post(
                "/api/v1/copilot/chat",
                headers=headers,
                json={"message": message, "conversation_id": conversation_id},
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _audit(self, tenant_id: str) -> dict:
        events = read_audit_log(tenant_id, limit=1)
        self.assertTrue(events)
        return events[0]["detail"]

    def _assert_zero_provider(self, tenant_id: str) -> None:
        audit = self._audit(tenant_id)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def _assert_no_bad_translation_message(self, answer: str) -> None:
        lowered = answer.lower()
        self.assertNotIn("translation failed", lowered)
        self.assertNotIn("language constraints", lowered)
        self.assertNotIn("cannot be answered in azerbaijani", lowered)
        self.assertNotIn("tam keyfiyy", lowered)

    def test_glued_azerbaijani_capability_is_zero_provider(self):
        message = f"n{AZ_E}l{AZ_E}red{AZ_E}bilirs{AZ_E}n"
        payload = self._post_no_provider("dashboard-capability-glued", message)
        self.assertEqual(payload["intent"], "capability_help")
        self.assertEqual(payload["language"], "az")
        self.assertEqual(payload["tools_used"], [])
        self.assertIn("DSPM", payload["answer"])
        self._assert_no_bad_translation_message(payload["answer"])
        self._assert_zero_provider("dashboard-capability-glued")

    def test_medium_count_uses_dashboard_scan_summary(self):
        message = f"ne{AZ_C}{AZ_E} {AZ_E}d{AZ_E}d medium tap{AZ_I_DOTLESS}nt{AZ_I_DOTLESS} var?"
        payload = self._post_no_provider("dashboard-medium-count", message)
        self.assertEqual(payload["task_type"], "severity_count")
        self.assertIn("13", payload["answer"])
        self.assertIn("MEDIUM", payload["answer"])
        self.assertNotIn("cavab ver", payload["answer"].lower())
        self._assert_no_bad_translation_message(payload["answer"])
        self._assert_zero_provider("dashboard-medium-count")

    def test_list_two_medium_findings_stores_context(self):
        message = f"2 d{AZ_E}n{AZ_E} medium tap{AZ_I_DOTLESS}nt{AZ_I_DOTLESS} {AZ_C}{AZ_I_DOTLESS}xart"
        tenant_id = "dashboard-medium-list"
        payload = self._post_no_provider(tenant_id, message)
        self.assertEqual(payload["task_type"], "severity_findings_list")
        self.assertIn("medium_project_013.txt", payload["answer"])
        self.assertIn("medium_project_012.txt", payload["answer"])
        self.assertNotIn("medium_project_011.txt", payload["answer"])
        principal_user = f"{tenant_id}-viewer"
        from backend.security import Principal

        context = asyncio.run(load_session_context(Principal(subject=principal_user, role="viewer", tenant_id=tenant_id), "dashboard-reliability-conv"))
        self.assertEqual(len(context.get("last_shown_items") or []), 2)
        self._assert_zero_provider(tenant_id)

    def test_compare_two_medium_findings_is_deterministic(self):
        message = f"2 d{AZ_E}n{AZ_E} medium tap{AZ_I_DOTLESS}nt{AZ_I_DOTLESS} {AZ_C}{AZ_I_DOTLESS}xart v{AZ_E} m{AZ_U}qayis{AZ_E} et"
        payload = self._post_no_provider("dashboard-medium-compare", message)
        self.assertEqual(payload["task_type"], "severity_findings_compare")
        self.assertIn("medium_project_013.txt", payload["answer"])
        self.assertIn("medium_project_012.txt", payload["answer"])
        self.assertIn("MEDIUM", payload["answer"])
        self.assertRegex(payload["answer"].lower(), r"m[uü]qayis|compare|f[əe]rq|difference")
        self.assertNotIn("Mövcud DSPM", payload["answer"])
        self._assert_no_bad_translation_message(payload["answer"])
        self._assert_zero_provider("dashboard-medium-compare")

    def test_noisy_transliterated_medium_compare_is_deterministic(self):
        payload = self._post_no_provider("dashboard-medium-noisy-compare", "deyirem ki 2 dene medium tapintini muqayise ele")
        self.assertEqual(payload["task_type"], "severity_findings_compare")
        self.assertIn("medium_project_013.txt", payload["answer"])
        self.assertIn("medium_project_012.txt", payload["answer"])
        self._assert_zero_provider("dashboard-medium-noisy-compare")

    def test_user_correction_with_count_does_not_use_selected_finding_detail(self):
        tenant_id = "dashboard-medium-correction"
        self._post_no_provider(tenant_id, "2 dene medium tapintini muqayise ele")
        message = f"niy{AZ_E} ver{AZ_E}bilmiy{AZ_E}s{AZ_E}n ki 13 {AZ_E}d{AZ_E}d var da"
        payload = self._post_no_provider(tenant_id, message)
        self.assertIn("13", payload["answer"])
        self.assertNotIn("project_plan_training_001.docx", payload["answer"])
        self.assertNotIn("Selected finding", payload["answer"])
        self._assert_no_bad_translation_message(payload["answer"])
        self._assert_zero_provider(tenant_id)

    def test_azerbaijani_complaint_does_not_use_selected_finding_detail(self):
        tenant_id = "dashboard-az-complaint"
        self._post_no_provider(tenant_id, "2 dene medium tapintini muqayise ele")
        message = f"niy{AZ_E} bu tap{AZ_I_DOTLESS}nt{AZ_I_DOTLESS} haqq{AZ_I_DOTLESS}nda m{AZ_E}lumat verdin m{AZ_E}n bel{AZ_E} bir {AZ_S}ey ist{AZ_E}m{AZ_E}dim ax{AZ_I_DOTLESS}"
        payload = self._post_no_provider(tenant_id, message)
        self.assertEqual(payload["intent"], "complaint_about_wrong_route")
        self.assertEqual(payload["task_type"], "complaint_about_wrong_route")
        self.assertNotIn("project_plan_training_001.docx", payload["answer"])
        self.assertNotIn("medium_project_013.txt", payload["answer"])
        self.assertNotIn("Selected finding", payload["answer"])
        self._assert_no_bad_translation_message(payload["answer"])
        self._assert_zero_provider(tenant_id)

    def test_english_complaint_and_meta_do_not_use_selected_finding_detail(self):
        tenant_id = "dashboard-en-complaint"
        self._post_no_provider(tenant_id, "2 dene medium tapintini muqayise ele")
        for message in ("Why give information about that alert i didnt want", "are u okay?", "you are not okay"):
            payload = self._post_no_provider(tenant_id, message)
            if "didnt want" in message:
                self.assertEqual(payload["intent"], "complaint_about_wrong_route")
                self.assertEqual(payload["task_type"], "complaint_about_wrong_route")
            else:
                self.assertEqual(payload["intent"], "complaint_or_misunderstanding")
            self.assertNotIn("project_plan_training_001.docx", payload["answer"])
            self.assertNotIn("medium_project_013.txt", payload["answer"])
            self.assertNotIn("I am functioning normally", payload["answer"])
            self.assertNotIn("Selected finding", payload["answer"])
            self._assert_no_bad_translation_message(payload["answer"])
            self._assert_zero_provider(tenant_id)


if __name__ == "__main__":
    unittest.main()
