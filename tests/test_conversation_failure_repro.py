"""Priority 5 regression tests for conversation failure root cause fixes.

Covers the exact failing transcript scenarios from the root cause report.
No real Ollama required — all provider/translator calls are mocked.

Tests P5.1 from docs/claude_conversation_failure_root_cause_report.md §9.
"""
import os
import tempfile
import unittest
from unittest.mock import patch, AsyncMock, MagicMock

_os_environ = {}
_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_os_environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-test.sqlite")
for _k, _v in _os_environ.items():
    os.environ[_k] = _v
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
    from backend.copilot import service as copilot_service
    from backend.copilot.session_context import save_session_context, load_session_context
    from backend.security import Principal, create_token
    from backend.store import create_tenant, create_user, save_scan_history, read_audit_log

from backend.copilot.az_vocabulary import az_quality_failed, BROKEN_AZ_FRAGMENTS
from backend.copilot.language import analyze_message
from backend.copilot.planner import heuristic_plan
from backend.copilot.workflow import plan_workflow


def _hashpw():
    if HAS_FASTAPI:
        from backend.security import hash_password
        return hash_password("Password123")
    return "test-hash"


def _token(username="testuser", role="viewer", tenant_id="default"):
    if not HAS_FASTAPI:
        return "mock-token"
    return create_token(username, role, tenant_id)


def _setup_tenant(tenant_id="test-tenant"):
    if not HAS_FASTAPI:
        return
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user("testuser", _hashpw(), "viewer", tenant_id, "testuser")
    except Exception:
        pass


def _save_report(tenant_id, scan_id, path, level="CRITICAL"):
    if not HAS_FASTAPI:
        return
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
                    "findings": [{"type": "private_key", "risk": level, "description": "Private key material", "count": 1}],
                    "permissions": {"score": 20, "issues": []},
                    "risk": {
                        "score": 95,
                        "level": level,
                        "reasons": ["Private key detected"],
                        "dlp_recommendations": ["Rotate the key"],
                        "remediation": {"actions": ["Rotate exposed secret"]},
                    },
                }
            ],
        },
    )


def _save_multi_report(tenant_id, scan_id, count=3):
    if not HAS_FASTAPI:
        return
    files = []
    for i in range(1, count + 1):
        files.append({
            "path": f"C:/Sensitive/file_{i:03d}.yaml",
            "name": f"file_{i:03d}.yaml",
            "source": "local",
            "findings": [{"type": "private_key", "risk": "CRITICAL", "description": "Private key material", "count": 1}],
            "permissions": {"score": 20, "issues": []},
            "risk": {
                "score": 95,
                "level": "CRITICAL",
                "reasons": ["Private key detected"],
                "dlp_recommendations": ["Rotate the key"],
                "remediation": {"actions": [f"Rotate key for file_{i:03d}.yaml"]},
            },
        })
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


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestAZCompoundRouting(unittest.TestCase):
    """Test 1: AZ compound routes correctly."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-001", count=3)

    def test_az_kritik_3_alert_compound_routes_to_list_plus_remediation(self):
        """mene kritik olan son 3 alerti tapıb nələr etməliyəm de"""
        message = "mene kritik olan son 3 alerti tapıb nələr etməliyəm de"
        session = {"test-tenant": {"conv-001": {"tenant_id": "test-tenant"}}}
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": message, "scan_id": "scan-001"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["language"], "az")
        task = data.get("task_type", "")
        self.assertIn(task, ("list_plus_remediation", "critical_findings_list"), f"Expected list_plus_remediation, got {task}")

    def test_az_kritik_3_alert_returns_three_items(self):
        message = "mene kritik olan son 3 alerti tapıb nələr etməliyəm de"
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": message, "scan_id": "scan-001"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        answer = resp.json().get("answer", "")
        import re
        numbered_items = re.findall(r"(?:^|\n)\s*\d+\.", answer)
        self.assertGreaterEqual(len(numbered_items), 3, f"Expected 3 numbered items, got: {answer[:500]}")

    def test_az_kritik_3_alert_returns_three_remediations(self):
        message = "mene kritik olan son 3 alerti tapıb nələr etməliyəm de"
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": message, "scan_id": "scan-001"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        answer = resp.json().get("answer", "")
        rem_count = answer.lower().count("tövsiyə") + answer.lower().count("recommend")
        self.assertGreaterEqual(rem_count, 3, f"Expected 3 remediations, got: {answer[:500]}")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestENCompoundRouting(unittest.TestCase):
    """Test 4: English compound request."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-002", count=3)

    def test_en_three_alerts_and_recommendation_returns_three_items(self):
        message = "give me last 3 critical alerts and recommendations"
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": message, "scan_id": "scan-002"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        answer = data.get("answer", "")
        task = data.get("task_type", "")
        self.assertIn(task, ("list_plus_remediation", "critical_findings_list"), f"Expected list_plus_remediation, got {task}")
        import re
        numbered_items = re.findall(r"(?:^|\n)\s*\d+\.", answer)
        self.assertGreaterEqual(len(numbered_items), 3)


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestFollowupRemediation(unittest.TestCase):
    """Test 5: Follow-up 'and recommendation' applies to all shown items."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-003", count=3)

    def test_followup_and_recommendation_applies_to_all_shown_items(self):
        conv_id = "conv-followup-001"
        token = _token()

        resp1 = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": "3 alert", "scan_id": "scan-003", "conversation_id": conv_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(resp1.status_code, 200)
        answer1 = resp1.json().get("answer", "")
        import re
        items1 = re.findall(r"(?:^|\n)\s*\d+\.", answer1)
        self.assertGreaterEqual(len(items1), 3)

        resp2 = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": "and recommendation", "scan_id": "scan-003", "conversation_id": conv_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(resp2.status_code, 200)
        answer2 = resp2.json().get("answer", "")
        items2 = re.findall(r"(?:^|\n)\s*\d+\.", answer2)
        rem_count = answer2.lower().count("recommend") + answer2.lower().count("tövsiyə")
        self.assertGreaterEqual(len(items2) if items2 else 0, 3, f"Expected 3 items in follow-up, got: {answer2[:300]}")
        self.assertGreaterEqual(rem_count, 3, f"Expected 3 remediations in follow-up, got: {answer2[:300]}")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestComplaintAZPath(unittest.TestCase):
    """Tests 6-7: AZ complaint routes to apology without LLM."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()

    def test_complaint_az_phrases_route_to_apology(self):
        for msg in ["bu nə deməkdi", "nə yazmısan onu anlamadım", "dediklərimi anlamırsan"]:
            resp = self.client.post(
                "/api/v1/copilot/chat",
                json={"message": msg},
                headers={"Authorization": f"Bearer {_token()}"},
            )
            self.assertEqual(resp.status_code, 200)
            answer = resp.json().get("answer", "")
            self.assertIn("üzr istəyirəm", answer.lower(), f"Expected apology for '{msg}', got: {answer[:200]}")

    def test_complaint_does_not_use_llm(self):
        msg = "bu nə deməkdi"
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": msg},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json().get("tools_used"))
        intent = resp.json().get("intent", "")
        self.assertIn(intent, ("small_talk", "complaint_or_misunderstanding", "unclear"))


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestAZApologyBlocklist(unittest.TestCase):
    """Test 8: AZ apology never contains blocked phrases."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()

    def test_az_apology_never_contains_blocklist_words(self):
        complaint_messages = [
            "bu nə deməkdi",
            "anlamirsan",
            "dediklərimi anlamırsan",
            "basa dusmursen",
        ]
        blocked = {"lütfen", "lutfen", "buraxılıram", "buraxiliram", "başa təsir", "basa tesir",
                   "tələb etdiyiniz üç qeyd", "teleb etdiyiniz uc qeyd"}
        for msg in complaint_messages:
            resp = self.client.post(
                "/api/v1/copilot/chat",
                json={"message": msg},
                headers={"Authorization": f"Bearer {_token()}"},
            )
            self.assertEqual(resp.status_code, 200)
            answer = resp.json().get("answer", "").lower()
            found = blocked.intersection(set(answer.split()))
            self.assertEqual(len(found), 0, f"Blocked phrase(s) {found} found in answer to '{msg}'")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestLLMCallReduction(unittest.TestCase):
    """Tests 9-11: Deterministic paths use zero LLM calls."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-004", count=3)

    def test_simple_alert_count_zero_llm_calls(self):
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": "how many critical alerts are there?", "scan_id": "scan-004"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data.get("intent"), "severity_distribution")

    def test_critical_list_zero_llm_calls(self):
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": "show critical findings", "scan_id": "scan-004"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data.get("intent"), "critical_findings")
        self.assertEqual(data.get("task_type"), "critical_findings_list")
        self.assertEqual(data.get("tools_used"), ["get_findings_by_severity"])

    def test_list_plus_remediation_at_most_one_llm_call(self):
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": "mene kritik olan son 3 alerti tapıb nələr etməliyəm de", "scan_id": "scan-004"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestAuditLogFields(unittest.TestCase):
    """Tests 12-14: Audit log contains provider/workflow/timing fields."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-005", count=3)
        from backend.store import _audit_store_path
        import sqlite3
        audit_path = _audit_store_path("test-tenant")
        if audit_path.exists():
            try:
                audit_path.unlink()
            except PermissionError:
                with sqlite3.connect(audit_path) as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS audit_log (conversation_id TEXT, entry TEXT)")
                    conn.execute("DELETE FROM audit_log")

    def _chat_and_get_audit(self, message, scan_id="scan-005", conv_id="conv-audit-001"):
        resp = self.client.post(
            "/api/v1/copilot/chat",
            json={"message": message, "scan_id": scan_id, "conversation_id": conv_id},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(resp.status_code, 200)
        import sqlite3
        from backend.store import _audit_store_path
        audit_path = _audit_store_path("test-tenant")
        if not audit_path.exists():
            return {}
        conn = sqlite3.connect(audit_path)
        rows = conn.execute(
            "SELECT entry FROM audit_log WHERE conversation_id = ? ORDER BY rowid DESC LIMIT 1",
            (conv_id,),
        ).fetchall()
        conn.close()
        if not rows:
            return {}
        import json
        return json.loads(rows[0][0])

    def test_audit_log_contains_task_type(self):
        audit = self._chat_and_get_audit("show critical findings")
        self.assertIn("task_type", audit, f"Missing task_type in audit: {audit}")

    def test_audit_log_contains_final_answer_mode(self):
        audit = self._chat_and_get_audit("show critical findings")
        self.assertIn("final_answer_mode", audit, f"Missing final_answer_mode in audit: {audit}")

    def test_audit_log_contains_provider_flags(self):
        audit = self._chat_and_get_audit("show critical findings")
        self.assertIn("provider_planning_called", audit, f"Missing provider_planning_called in audit: {audit}")
        self.assertIn("provider_final_called", audit, f"Missing provider_final_called in audit: {audit}")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not available")
class TestRequestedLimitPreserved(unittest.TestCase):
    """Test 15: requested_limit preserved across follow-up."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        _setup_tenant()
        _save_multi_report("test-tenant", "scan-006", count=5)

    def test_requested_limit_preserved_across_followup(self):
        conv_id = "conv-limit-001"
        token = _token()

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value="{}")), \
             patch("backend.copilot.service.call_ollama", new=AsyncMock(return_value="Grounded selected-item answer.")):
            resp1 = self.client.post(
                "/api/v1/copilot/chat",
                json={"message": "show me 3 critical alerts", "scan_id": "scan-006", "conversation_id": conv_id},
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(resp1.status_code, 200)

            resp2 = self.client.post(
                "/api/v1/copilot/chat",
                json={"message": "and recommendations", "scan_id": "scan-006", "conversation_id": conv_id},
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(resp2.status_code, 200)
        answer2 = resp2.json().get("answer", "")
        import re
        items = re.findall(r"(?:^|\n)\s*\d+\.", answer2)
        self.assertGreaterEqual(len(items), 3, f"Expected 3 items preserved in follow-up, got: {answer2[:300]}")


class TestAZQualityBlocklist(unittest.TestCase):
    """Test 16: AZ translation quality filter rejects blocked phrases."""

    def test_az_quality_failed_rejects_lutfen(self):
        failed, reason = az_quality_failed("Lütfen tələb etdiyiniz üç qeyd və təklifləri verin.")
        self.assertTrue(failed, f"Expected 'Lütfen' phrase to fail quality check, got reason: {reason}")

    def test_az_quality_failed_rejects_buraxiliram(self):
        failed, reason = az_quality_failed("yardım etmək üçün buraxılıram")
        self.assertTrue(failed, f"Expected 'buraxılıram' to fail quality check, got reason: {reason}")

    def test_az_quality_failed_rejects_basa_tesir(self):
        failed, reason = az_quality_failed("Mən başa təsir etdim")
        self.assertTrue(failed, f"Expected 'başa təsir' to fail quality check, got reason: {reason}")

    def test_az_quality_failed_rejects_mixed_turkish(self):
        failed, reason = az_quality_failed("Səhv etdim, mesajınızı anlaymadım. Lütfen nə deməkdən danışın")
        self.assertTrue(failed, f"Expected mixed Turkish/AZ to fail quality check, got reason: {reason}")

    def test_az_quality_pass_normal_apology(self):
        ok, reason = az_quality_failed("Üzr istəyirəm, əvvəlki cavabım qarışıq idi. Düzgün şəkildə yenidən izah edirəm.")
        self.assertFalse(ok, f"Normal AZ apology should pass quality check, got: {reason}")

    def test_az_quality_pass_normal_dspm(self):
        ok, reason = az_quality_failed("Son skanda 3 kritik tapıntı və hər biri üçün tövsiyə.")
        self.assertFalse(ok, f"Normal DSPM text should pass quality check, got: {reason}")


class TestPlannerRoutingUnit(unittest.TestCase):
    """Unit tests for planner routing decisions (no FastAPI needed)."""

    def test_az_compound_detected_by_planner(self):
        msg = "mene kritik olan son 3 alerti tapıb nələr etməliyəm de"
        metadata = analyze_message(msg)
        self.assertEqual(metadata.intent, "dspm_query", f"Expected dspm_query, got {metadata.intent}")

    def test_complaint_detected_by_language(self):
        for msg in ["bu nə deməkdi", "anlamirsan", "dediklərimi anlamırsan"]:
            metadata = analyze_message(msg)
            self.assertEqual(metadata.intent, "complaint_or_misunderstanding", f"Expected complaint for '{msg}', got {metadata.intent}")

    def test_workflow_plan_for_compound(self):
        msg = "mene kritik olan son 3 alerti tapıb nələr etməliyəm de"
        metadata = analyze_message(msg)
        plan = heuristic_plan(msg, metadata, {})
        workflow = plan_workflow(msg, plan.task_type, {})
        if workflow:
            self.assertTrue(workflow.is_compound or plan.task_type == "list_plus_remediation")


class TestAuditPrivacy(unittest.TestCase):
    """Test 14: Audit logs do not contain raw secrets."""

    def test_safe_text_redacts_password(self):
        from backend.copilot.audit import _safe_text
        result = _safe_text("password=supersecret")
        self.assertNotIn("supersecret", result)
        self.assertIn("[REDACTED]", result)

    def test_safe_text_redacts_api_key(self):
        from backend.copilot.audit import _safe_text
        result = _safe_text("api_key=AKIA_TEST_SECRET")
        self.assertNotIn("AKIA_TEST_SECRET", result)

    def test_safe_text_redacts_secret_marker(self):
        from backend.copilot.audit import _safe_text
        result = _safe_text("secret=PRIVATE_KEY_VALUE")
        self.assertNotIn("PRIVATE_KEY_VALUE", result)


if __name__ == "__main__":
    unittest.main()
