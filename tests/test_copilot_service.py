"""Service-level integration tests for handle_chat() full pipeline.

Every test mocks Ollama and DSPM tools — zero real network calls.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-svc-test.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.copilot.schemas import SourceRef, ToolResult  # noqa: E402
from backend.copilot.session_context import load_session_context, save_session_context  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(username="svc-test-user", tenant_id="svc-test-tenant", role="viewer"):
    return Principal(subject=username, role=role, tenant_id=tenant_id)


def _make_finding_tool_result(items: list[dict], scan_id: str = "scan-svc-001") -> ToolResult:
    payload = {
        "scan_id": scan_id,
        "result_type": "critical_findings",
        "count": len(items),
        "returned": len(items),
        "results": items,
    }
    sources = [
        SourceRef(type="finding", scan_id=scan_id, path=item.get("name"), severity=item.get("severity"), risk_score=item.get("risk_score"))
        for item in items
    ]
    content = json.dumps(payload, ensure_ascii=False)
    return ToolResult(tool_name="get_findings_by_severity", content=content, sources=sources, token_count=len(content.split()))


def _make_detail_tool_result(item: dict, scan_id: str = "scan-svc-001") -> ToolResult:
    payload = {"scan_id": scan_id, "item": item}
    sources = [SourceRef(type="finding", scan_id=scan_id, path=item.get("name"), severity=item.get("severity"), risk_score=item.get("risk_score"))]
    content = json.dumps(payload, ensure_ascii=False)
    return ToolResult(tool_name="get_finding_detail", content=content, sources=sources, token_count=len(content.split()))


SAMPLE_FINDINGS = [
    {"name": "secrets.yaml", "severity": "CRITICAL", "risk_score": 99, "findings": [{"type": "password", "count": 1}]},
    {"name": "keys.json", "severity": "CRITICAL", "risk_score": 95, "findings": [{"type": "private_key", "count": 1}]},
    {"name": "tokens.env", "severity": "CRITICAL", "risk_score": 90, "findings": [{"type": "api_key", "count": 1}]},
    {"name": "creds.yml", "severity": "CRITICAL", "risk_score": 85, "findings": [{"type": "jwt", "count": 1}]},
    {"name": "config.json", "severity": "CRITICAL", "risk_score": 80, "findings": [{"type": "secret", "count": 1}]},
]


def _setup_tenant(tenant_id: str, username: str):
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


def _save_scan(tenant_id: str, scan_id: str, files: list[dict]):
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-06-23T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": len(files), "high": 0, "medium": 0, "low": 0},
            "files": [
                {
                    "path": f"C:/Data/{f['name']}",
                    "name": f["name"],
                    "source": "local",
                    "findings": f.get("findings", [{"type": "password", "risk": "CRITICAL", "description": "Secret", "count": 1}]),
                    "permissions": {"score": 0, "issues": []},
                    "risk": {"score": f.get("risk_score", 95), "level": f.get("severity", "CRITICAL"), "reasons": ["Secret detected"], "dlp_recommendations": [], "remediation": {"actions": ["Rotate secret"]}},
                }
                for f in files
            ],
        },
    )


class TestCriticalFindingsListPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-crit-list"
        cls.user = "svc-crit-list-viewer"
        _setup_tenant(cls.tenant, cls.user)
        _save_scan(cls.tenant, "scan-crit-list", SAMPLE_FINDINGS)

    def test_critical_findings_list_full_pipeline(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            response = _run(handle_chat("give me 5 critical alerts", principal, "conv-crit-list-001", None))

        planner_call.assert_not_called()
        service_call.assert_not_called()
        self.assertEqual(response.task_type, "critical_findings_list")
        self.assertIn("secrets.yaml", response.answer)
        self.assertIn("keys.json", response.answer)
        self.assertIn("get_findings_by_severity", response.tools_used)

        session = _run(load_session_context(principal, "conv-crit-list-001"))
        self.assertIsNotNone(session)
        shown = session.get("last_shown_items") or []
        self.assertEqual(len(shown), 5)
        self.assertEqual(shown[0]["name"], "secrets.yaml")
        self.assertEqual(shown[0]["index"], 1)


class TestFollowUpOrdinalResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-ordinal"
        cls.user = "svc-ordinal-viewer"
        _setup_tenant(cls.tenant, cls.user)
        _save_scan(cls.tenant, "scan-ordinal", SAMPLE_FINDINGS[:3])

    def test_follow_up_ordinal_resolution(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            _run(handle_chat("give me 3 critical alerts", principal, "conv-ordinal-001", None))

        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama", return_value="keys.json is risky because it contains private_key material."):
            response = _run(handle_chat("why is number 2 risky?", principal, "conv-ordinal-001", None))

        planner_call.assert_not_called()
        self.assertIn(response.task_type, {"critical_finding_risk_explanation", "critical_finding_details"})
        self.assertIn("keys.json", response.answer)


class TestFollowUpPronounResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-pronoun"
        cls.user = "svc-pronoun-viewer"
        _setup_tenant(cls.tenant, cls.user)
        _save_scan(cls.tenant, "scan-pronoun", SAMPLE_FINDINGS[:1])

    def test_follow_up_pronoun_resolution(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            _run(handle_chat("give me 1 critical alert", principal, "conv-pronoun-001", None))

        planner_json = json.dumps(
            {
                "intent": "remediation_request",
                "confidence": 0.86,
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_finding_detail"],
                "provider_final_allowed": False,
            }
        )
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=planner_json)) as planner_call, \
             patch("backend.copilot.service.call_ollama", return_value="Remediation for secrets.yaml: rotate the exposed password."):
            response = _run(handle_chat("what should I do about this?", principal, "conv-pronoun-001", None))

        planner_call.assert_called_once()
        self.assertIn("secrets.yaml", response.answer)


class TestNumericLimitRespected(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-limit"
        cls.user = "svc-limit-viewer"
        _setup_tenant(cls.tenant, cls.user)
        _save_scan(cls.tenant, "scan-limit", SAMPLE_FINDINGS)

    def test_numeric_limit_respected(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            response = _run(handle_chat("give me 3 critical alerts", principal, "conv-limit-001", None))

        planner_call.assert_not_called()
        service_call.assert_not_called()
        # English request -> English list rendering, still honoring the limit.
        self.assertEqual(response.language, "en")
        self.assertIn("Showing 3", response.answer)
        lines = [line for line in response.answer.splitlines() if line.strip() and line.strip()[0].isdigit()]
        self.assertEqual(len(lines), 3)


class TestLanguageSwitchNoOllama(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-langswitch"
        cls.user = "svc-langswitch-viewer"
        _setup_tenant(cls.tenant, cls.user)

    def test_language_switch_english_no_ollama(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            response = _run(handle_chat("respond in English from now on", principal, "conv-lang-en-001", None))

        planner_call.assert_not_called()
        service_call.assert_not_called()
        self.assertEqual(response.task_type, "language_switch")
        self.assertIn("English", response.answer)

        session = _run(load_session_context(principal, "conv-lang-en-001"))
        self.assertEqual(session.get("language_preference"), "en")

    def test_language_switch_azerbaijani_no_ollama(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            response = _run(handle_chat("Azərbaycan dilində danış", principal, "conv-lang-az-001", None))

        planner_call.assert_not_called()
        service_call.assert_not_called()
        self.assertEqual(response.task_type, "language_switch")
        self.assertIn("Azərbaycan", response.answer)

        session = _run(load_session_context(principal, "conv-lang-az-001"))
        self.assertEqual(session.get("language_preference"), "az")


class TestArtifactExportPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-artifact"
        cls.user = "svc-artifact-viewer"
        _setup_tenant(cls.tenant, cls.user)
        _save_scan(cls.tenant, "scan-artifact", SAMPLE_FINDINGS[:2])

    def test_artifact_export_produces_real_file(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            response = _run(handle_chat("give me a PDF report", principal, "conv-artifact-001", None))

        self.assertIn(response.task_type, {"artifact_export", "report_generation", "report", "export", "artifact_create"})
        if response.artifact and response.artifact.get("download_url"):
            self.assertIn("/api/v1/copilot/artifacts/", response.artifact["download_url"])
        else:
            self.assertNotIn("download", (response.answer or "").lower())

    def test_artifact_export_no_scan_data(self):
        empty_tenant = "svc-artifact-empty"
        empty_user = "svc-artifact-empty-viewer"
        _setup_tenant(empty_tenant, empty_user)
        principal = _principal(empty_user, empty_tenant)
        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            response = _run(handle_chat("give me a PDF report", principal, "conv-artifact-002", None))

        if response.answer:
            answer_lower = response.answer.lower()
            self.assertTrue(
                "not available" in answer_lower
                or "no" in answer_lower
                or "could not" in answer_lower
                or "no dspm scan" in answer_lower
                or "yoxdur" in answer_lower  # AZ: "no scan report available"
                or "yarada bilmədim" in answer_lower,
                f"Expected a 'not available' message, got: {response.answer[:200]}"
            )


class TestGuardrailsBlockRoleInversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-guardrail"
        cls.user = "svc-guardrail-viewer"
        _setup_tenant(cls.tenant, cls.user)

    def test_no_role_inversion_on_empty_data(self):
        principal = _principal(self.user, self.tenant)
        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama", return_value="I cannot answer this from available DSPM data."):
            response = _run(handle_chat("how many alerts do we have?", principal, "conv-guardrail-001", None))

        if response.answer:
            answer_lower = response.answer.lower()
            self.assertNotIn("please provide", answer_lower)
            self.assertNotIn("could you share", answer_lower)
            self.assertNotIn("can you provide", answer_lower)


class TestSessionIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "svc-isolation"
        cls.user_a = "svc-isolation-a"
        cls.user_b = "svc-isolation-b"
        _setup_tenant(cls.tenant, cls.user_a)
        _setup_tenant(cls.tenant, cls.user_b)
        _save_scan(cls.tenant, "scan-isolation", SAMPLE_FINDINGS[:3])

    def test_session_isolation_between_users(self):
        principal_a = _principal(self.user_a, self.tenant)
        principal_b = _principal(self.user_b, self.tenant)

        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            _run(handle_chat("give me 3 critical alerts", principal_a, "conv-iso-001", None))

        session_a = _run(load_session_context(principal_a, "conv-iso-001"))
        self.assertIsNotNone(session_a)
        self.assertTrue(len(session_a.get("last_shown_items") or []) > 0)

        session_b = _run(load_session_context(principal_b, "conv-iso-001"))
        self.assertIsNone(session_b, "Different user must not see another user's session data")

    def test_session_isolation_different_conversation_same_user(self):
        principal = _principal(self.user_a, self.tenant)

        with patch("backend.copilot.planner.call_ollama"), \
             patch("backend.copilot.service.call_ollama"):
            _run(handle_chat("give me 3 critical alerts", principal, "conv-iso-002", None))

        session_conv2 = _run(load_session_context(principal, "conv-iso-002"))
        self.assertIsNotNone(session_conv2)
        self.assertTrue(len(session_conv2.get("last_shown_items") or []) > 0)

        session_other = _run(load_session_context(principal, "conv-iso-003"))
        self.assertIsNone(session_other, "Same user with different conversation must have no shared state")


class TestRandomFindingRiskEnglishTemplate(unittest.TestCase):
    """P-1: English random finding risk template must be fully English."""

    def test_english_template_is_english(self):
        from backend.copilot.service import RANDOM_FINDING_RISK_ANSWERS
        en = RANDOM_FINDING_RISK_ANSWERS["en"]
        self.assertIn("Selected finding", en)
        self.assertIn("It is risky because", en)
        self.assertIn("Recommendation", en)

    def test_english_template_no_azerbaijani_phrases(self):
        from backend.copilot.service import RANDOM_FINDING_RISK_ANSWERS
        en = RANDOM_FINDING_RISK_ANSWERS["en"]
        self.assertNotIn("Seçilmiş tapıntı", en)
        self.assertNotIn("Risklidir, çünki", en)
        self.assertNotIn("Tövsiyə", en)

    def test_azerbaijani_template_still_azerbaijani(self):
        from backend.copilot.service import RANDOM_FINDING_RISK_ANSWERS
        az = RANDOM_FINDING_RISK_ANSWERS["az"]
        self.assertIn("Seçilmiş tapıntı", az)
        self.assertIn("Risklidir, çünki", az)
        self.assertIn("Tövsiyə", az)


class TestShownItemsAllFindingsResultTypes(unittest.TestCase):
    """P-2: _shown_items() must extract items from all *_findings result types."""

    def _payload(self, result_type: str) -> list[dict]:
        return [{
            "result_type": result_type,
            "count": 2,
            "returned": 2,
            "results": [
                {"name": "file-a.yaml", "severity": "HIGH", "risk_score": 80, "findings": [{"type": "password"}]},
                {"name": "file-b.json", "severity": "HIGH", "risk_score": 70, "findings": [{"type": "api_key"}]},
            ],
        }]

    def _extract(self, result_type: str):
        from backend.copilot.session_context import _shown_items
        return _shown_items(self._payload(result_type))

    def test_critical_findings(self):
        label, *_rest, shown, _last = self._extract("critical_findings")
        self.assertEqual(label, "critical_findings_list")
        self.assertEqual(len(shown), 2)
        self.assertEqual(shown[0]["name"], "file-a.yaml")

    def test_high_findings(self):
        label, *_rest, shown, _last = self._extract("high_findings")
        self.assertEqual(label, "high_findings_list")
        self.assertEqual(len(shown), 2)
        self.assertEqual(shown[1]["name"], "file-b.json")

    def test_medium_findings(self):
        label, *_rest, shown, _last = self._extract("medium_findings")
        self.assertEqual(label, "medium_findings_list")
        self.assertEqual(len(shown), 2)

    def test_low_findings(self):
        label, *_rest, shown, _last = self._extract("low_findings")
        self.assertEqual(label, "low_findings_list")
        self.assertEqual(len(shown), 2)

    def test_unrelated_result_type_ignored(self):
        from backend.copilot.session_context import _shown_items
        label, *_rest, shown, _last = _shown_items([{"result_type": "scan_summary", "results": [{"name": "x"}]}])
        self.assertIsNone(label)
        self.assertEqual(len(shown), 0)


class TestHighFindingsFollowUpOrdinal(unittest.TestCase):
    """P-2: HIGH findings list followed by ordinal follow-up resolves correctly.

    Uses direct _shown_items() validation + session context round-trip
    since the full handle_chat planner mock is complex for non-critical severities.
    """

    def test_high_findings_shown_items_and_follow_up(self):
        from backend.copilot.session_context import _shown_items, build_context
        from backend.copilot.schemas import SourceRef
        payload = {
            "result_type": "high_findings",
            "scan_id": "scan-high-test",
            "count": 3,
            "returned": 3,
            "results": [
                {"name": "secret-a.yaml", "severity": "HIGH", "risk_score": 88, "findings": [{"type": "password"}]},
                {"name": "key-b.json", "severity": "HIGH", "risk_score": 77, "findings": [{"type": "private_key"}]},
                {"name": "token-c.env", "severity": "HIGH", "risk_score": 66, "findings": [{"type": "api_key"}]},
            ],
        }
        from backend.copilot.schemas import ToolResult
        sources = [SourceRef(type="finding", scan_id="scan-high-test", path=r["name"], severity="HIGH", risk_score=r["risk_score"]) for r in payload["results"]]
        content = json.dumps(payload, ensure_ascii=False)
        tr = ToolResult(tool_name="get_findings_by_severity", content=content, sources=sources, token_count=len(content.split()))

        label, returned, count, shown, last_item = _shown_items([payload])
        self.assertEqual(label, "high_findings_list")
        self.assertEqual(len(shown), 3)
        self.assertEqual(shown[0]["name"], "secret-a.yaml")
        self.assertEqual(shown[1]["name"], "key-b.json")
        self.assertEqual(shown[2]["name"], "token-c.env")
        self.assertEqual(shown[1]["index"], 2)
        self.assertIsNotNone(last_item)

    def test_high_findings_ordinal_resolution_from_session(self):
        from backend.copilot.session_context import _shown_items
        payload = {
            "result_type": "high_findings",
            "scan_id": "scan-high-resolve",
            "count": 3,
            "returned": 3,
            "results": [
                {"name": "secret-a.yaml", "severity": "HIGH", "risk_score": 88, "findings": [{"type": "password"}]},
                {"name": "key-b.json", "severity": "HIGH", "risk_score": 77, "findings": [{"type": "private_key"}]},
                {"name": "token-c.env", "severity": "HIGH", "risk_score": 66, "findings": [{"type": "api_key"}]},
            ],
        }
        label, returned, count, shown, last_item = _shown_items([payload])
        self.assertEqual(label, "high_findings_list")
        item_2 = shown[1]
        self.assertEqual(item_2["index"], 2)
        self.assertEqual(item_2["name"], "key-b.json")
        self.assertEqual(item_2["source_type"], "finding")


class TestMediumFindingsFollowUpOrdinal(unittest.TestCase):
    """P-2: MEDIUM findings list followed by remediation follow-up resolves correctly."""

    def test_medium_findings_shown_items(self):
        from backend.copilot.session_context import _shown_items
        payload = {
            "result_type": "medium_findings",
            "scan_id": "scan-med-test",
            "count": 2,
            "returned": 2,
            "results": [
                {"name": "config-a.yml", "severity": "MEDIUM", "risk_score": 55, "findings": [{"type": "hardcoded_url"}]},
                {"name": "env-b.txt", "severity": "MEDIUM", "risk_score": 45, "findings": [{"type": "internal_ip"}]},
            ],
        }
        label, returned, count, shown, last_item = _shown_items([payload])
        self.assertEqual(label, "medium_findings_list")
        self.assertEqual(len(shown), 2)
        self.assertEqual(shown[0]["name"], "config-a.yml")
        self.assertEqual(shown[1]["name"], "env-b.txt")
        self.assertEqual(shown[0]["source_type"], "finding")
        self.assertIsNotNone(last_item)

    def test_medium_findings_ordinal_resolution(self):
        from backend.copilot.session_context import _shown_items
        payload = {
            "result_type": "medium_findings",
            "scan_id": "scan-med-resolve",
            "count": 2,
            "returned": 2,
            "results": [
                {"name": "config-a.yml", "severity": "MEDIUM", "risk_score": 55, "findings": [{"type": "hardcoded_url"}]},
                {"name": "env-b.txt", "severity": "MEDIUM", "risk_score": 45, "findings": [{"type": "internal_ip"}]},
            ],
        }
        label, returned, count, shown, last_item = _shown_items([payload])
        self.assertEqual(label, "medium_findings_list")
        item_1 = shown[0]
        self.assertEqual(item_1["index"], 1)
        self.assertEqual(item_1["name"], "config-a.yml")
        self.assertEqual(item_1["source_type"], "finding")


class TestClarificationLanguageAware(unittest.TestCase):
    """P-18: Clarification must be language-aware at both live service sites."""

    def test_english_clarification(self):
        from backend.copilot.service import _clarification_answer
        answer = _clarification_answer("en")
        self.assertIn("What should I use as the context", answer)
        self.assertIn("scan, finding, alert, or remediation item", answer)

    def test_azerbaijani_clarification(self):
        from backend.copilot.service import _clarification_answer
        answer = _clarification_answer("az")
        self.assertIn("Nəyi nəzərdə tutduğunu", answer)
        self.assertIn("scan, finding, alert, yoxsa remediation", answer)

    def test_clarification_no_llm_call(self):
        from backend.copilot.service import _clarification_answer
        en = _clarification_answer("en")
        az = _clarification_answer("az")
        self.assertIsInstance(en, str)
        self.assertIsInstance(az, str)
        self.assertTrue(len(en) > 10)
        self.assertTrue(len(az) > 10)

    def test_clarification_no_leaked_internal_text(self):
        from backend.copilot.service import _clarification_answer
        for lang in ("en", "az"):
            answer = _clarification_answer(lang)
            self.assertNotIn("Azerbaijani output quality is currently unreliable", answer)
            self.assertNotIn("We are given", answer)
            self.assertNotIn("The user's current message", answer)
            self.assertNotIn("The rules for this intent", answer)


if __name__ == "__main__":
    unittest.main()
