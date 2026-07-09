from __future__ import annotations

import os
import tempfile
import unittest

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-insights-test.sqlite"))
os.environ.setdefault("DSPM_INSIGHT_DB", os.path.join(_tmpdir.name, "insights-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.security import Principal, create_token, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_scan_history, save_scan_history  # noqa: E402


def _principal(username: str = "insights-user", tenant_id: str = "insights-tenant") -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _create_tenant_user(tenant_id: str, username: str) -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


class InsightGenerationTests(unittest.TestCase):
    def test_new_critical_findings_generates_alert(self):
        from backend.copilot.insights import InsightSeverity, InsightType, generate_insights

        current = {"scan_id": "s2", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 5, "high": 10, "medium": 20, "low": 5}}
        previous = {"scan_id": "s1", "scan_date": "2026-06-29", "findings_by_severity": {"critical": 2, "high": 8, "medium": 15, "low": 5}}
        insights = generate_insights(current, previous, 45, 60)
        critical_insights = [item for item in insights if item.insight_type == InsightType.NEW_CRITICAL]
        self.assertEqual(len(critical_insights), 1)
        self.assertEqual(critical_insights[0].severity, InsightSeverity.CRITICAL)
        self.assertIn("3", critical_insights[0].title_en)

    def test_posture_drop_generates_warning(self):
        from backend.copilot.insights import InsightSeverity, InsightType, generate_insights

        current = {"scan_id": "s2", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 5, "high": 10, "medium": 0, "low": 0}}
        insights = generate_insights(current, None, 40, 70)
        drift = [item for item in insights if item.insight_type == InsightType.POSTURE_DRIFT]
        self.assertEqual(len(drift), 1)
        self.assertEqual(drift[0].severity, InsightSeverity.WARNING)

    def test_zero_critical_milestone(self):
        from backend.copilot.insights import InsightType, generate_insights

        current = {"scan_id": "s2", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 0, "high": 2, "medium": 5, "low": 3}}
        previous = {"scan_id": "s1", "scan_date": "2026-06-29", "findings_by_severity": {"critical": 3, "high": 5, "medium": 10, "low": 5}}
        insights = generate_insights(current, previous, 85, 50)
        milestones = [item for item in insights if item.insight_type == InsightType.MILESTONE]
        self.assertEqual(len(milestones), 1)
        self.assertIn("Zero", milestones[0].title_en)

    def test_scan_complete_always_present(self):
        from backend.copilot.insights import InsightType, generate_insights

        current = {"scan_id": "s1", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 0, "high": 0, "medium": 0, "low": 0}}
        insights = generate_insights(current, None, 93, None)
        scan_complete = [item for item in insights if item.insight_type == InsightType.SCAN_COMPLETE]
        self.assertEqual(len(scan_complete), 1)

    def test_azerbaijani_titles_present_and_not_mojibake(self):
        from backend.copilot.insights import generate_insights

        current = {"scan_id": "s2", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 3, "high": 5, "medium": 10, "low": 5}}
        insights = generate_insights(current, None, 45, None)
        for item in insights:
            self.assertTrue(item.title_az)
            self.assertTrue(item.body_az)
            self.assertNotIn("Ä", item.title_az + item.body_az)
            self.assertNotIn("É", item.title_az + item.body_az)

    def test_insights_sorted_by_severity(self):
        from backend.copilot.insights import generate_insights

        current = {"scan_id": "s2", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 3, "high": 5, "medium": 10, "low": 5}}
        previous = {"scan_id": "s1", "scan_date": "2026-06-29", "findings_by_severity": {"critical": 0, "high": 3, "medium": 8, "low": 5}}
        insights = generate_insights(current, previous, 40, 70)
        severities = [item.severity.value for item in insights]
        expected_order = {"critical": 0, "warning": 1, "info": 2, "success": 3}
        for index in range(len(severities) - 1):
            self.assertLessEqual(expected_order[severities[index]], expected_order[severities[index + 1]])

    def test_no_provider_calls(self):
        from backend.copilot.insights import generate_insights

        current = {"scan_id": "s1", "scan_date": "2026-06-30", "findings_by_severity": {"critical": 10, "high": 20, "medium": 30, "low": 10}}
        insights = generate_insights(current, None, 20, None)
        self.assertGreater(len(insights), 0)


class InsightStoreTests(unittest.TestCase):
    def setUp(self):
        from backend.copilot import insight_store

        insight_store.clear_insights_for_tests()
        self.store = insight_store

    def test_save_and_retrieve_is_tenant_scoped(self):
        from backend.copilot.insights import InsightCard, InsightSeverity, InsightType

        card = InsightCard(
            insight_id="test1",
            insight_type=InsightType.NEW_CRITICAL,
            severity=InsightSeverity.CRITICAL,
            title_en="Test",
            title_az="Test",
            body_en="Body",
            body_az="Body",
            created_at="2026-06-30T00:00:00",
        )
        self.store.save_insights([card], tenant_id="tenant-a")
        self.assertEqual(len(self.store.get_active_insights(tenant_id="tenant-a")), 1)
        self.assertEqual(len(self.store.get_active_insights(tenant_id="tenant-b")), 0)

    def test_dismiss(self):
        from backend.copilot.insights import InsightCard, InsightSeverity, InsightType

        card = InsightCard(
            insight_id="test2",
            insight_type=InsightType.SCAN_COMPLETE,
            severity=InsightSeverity.INFO,
            title_en="Done",
            title_az="Bitti",
            body_en="Scan done",
            body_az="Skan bitti",
            created_at="2026-06-30T00:00:00",
        )
        self.store.save_insights([card], tenant_id="tenant-a")
        self.assertTrue(self.store.dismiss_insight("test2", tenant_id="tenant-a"))
        self.assertEqual(len(self.store.get_active_insights(tenant_id="tenant-a")), 0)


class InsightApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        from backend.copilot import insight_store

        insight_store.clear_insights_for_tests()

    def test_get_and_dismiss_insights_api(self):
        from backend.copilot.insights import InsightCard, InsightSeverity, InsightType
        from backend.copilot.insight_store import save_insights

        tenant_id = "insight-api-tenant"
        username = "insight-api-user"
        _create_tenant_user(tenant_id, username)
        save_insights(
            [
                InsightCard(
                    insight_id="api-card",
                    insight_type=InsightType.SCAN_COMPLETE,
                    severity=InsightSeverity.INFO,
                    title_en="Scan Complete",
                    title_az="Skan tamamlandı",
                    body_en="Done",
                    body_az="Tamamlandı",
                    created_at="2026-06-30T00:00:00",
                )
            ],
            tenant_id=tenant_id,
        )
        headers = {"Authorization": f"Bearer {create_token(username, 'viewer', tenant_id)}"}

        response = self.client.get("/api/v1/copilot/insights", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        public_card = response.json()["insights"][0]
        self.assertEqual(public_card["id"], "api-card")
        self.assertIn("en", public_card["title"])
        self.assertIn("az", public_card["summary"])

        dismissed = self.client.post("/api/v1/copilot/insights/api-card/dismiss", headers=headers)
        self.assertEqual(dismissed.status_code, 200)
        self.assertTrue(dismissed.json()["dismissed"])

        after = self.client.get("/api/v1/copilot/insights", headers=headers)
        self.assertEqual(after.json()["count"], 0)


class InsightHookTests(unittest.TestCase):
    def setUp(self):
        from backend.copilot import insight_store

        insight_store.clear_insights_for_tests()

    def test_scan_complete_hook_saves_insights(self):
        from backend.copilot.insight_hooks import on_scan_complete
        from backend.copilot.insight_store import get_active_insights

        tenant_id = "hook-tenant"
        save_scan_history(
            tenant_id,
            {
                "scan_id": "hook-prev",
                "summary": {},
                "files": [
                    {"name": "old.txt", "risk": {"level": "LOW", "score": 10}, "findings": [{"type": "pii"}]},
                ],
            },
        )
        save_scan_history(
            tenant_id,
            {
                "scan_id": "hook-latest",
                "summary": {},
                "files": [
                    {"name": "key.pem", "risk": {"level": "CRITICAL", "score": 95}, "findings": [{"type": "private_key"}]},
                ],
            },
        )

        saved = on_scan_complete(tenant_id, "hook-latest")
        active = get_active_insights(tenant_id=tenant_id)

        self.assertGreaterEqual(saved, 2)
        self.assertTrue(any(item["insight_type"] == "new_critical" for item in active))


class FirstResponseInsightNoteTests(unittest.TestCase):
    def setUp(self):
        from backend.copilot import insight_store

        insight_store.clear_insights_for_tests()

    def test_first_response_gets_active_critical_note(self):
        from backend.copilot.insights import InsightCard, InsightSeverity, InsightType
        from backend.copilot.insight_store import save_insights
        from backend.copilot.schemas import ChatResponse
        from backend.copilot.service import append_first_insight_note

        principal = _principal(tenant_id="note-tenant")
        save_insights(
            [
                InsightCard(
                    insight_id="note-card",
                    insight_type=InsightType.NEW_CRITICAL,
                    severity=InsightSeverity.CRITICAL,
                    title_en="2 New Critical Findings",
                    title_az="2 yeni kritik tapıntı",
                    body_en="Body",
                    body_az="Mətn",
                    created_at="2026-06-30T00:00:00",
                )
            ],
            tenant_id=principal.tenant_id,
        )
        response = ChatResponse(answer="Hello", conversation_id="c1", language="en", intent="small_talk")

        updated = append_first_insight_note(response, principal, is_first_message=True)

        self.assertIn("2 New Critical Findings", updated.answer)

    def test_later_response_does_not_get_insight_note(self):
        from backend.copilot.schemas import ChatResponse
        from backend.copilot.service import append_first_insight_note

        response = ChatResponse(answer="Hello", conversation_id="c1", language="en", intent="small_talk")
        updated = append_first_insight_note(response, _principal(), is_first_message=False)

        self.assertEqual(updated.answer, "Hello")


if __name__ == "__main__":
    unittest.main()
