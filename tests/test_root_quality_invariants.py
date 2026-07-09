"""Product-level root-quality invariants for the DSPM AI Copilot.

These tests encode the regression class from the real UI transcript:

- English conversations never receive Azerbaijani fallback/manual text.
- Evidence-sensitive questions (counts, severity breakdowns) are answered from
  real scan data, never invented by a provider-final call.
- Short severity follow-ups ("low?") use conversation context.
- Corrections about a wrong previous answer are handled as corrections and
  re-checked against evidence instead of repeating the wrong route.
- Final answers never contain mojibake.

Counts are computed dynamically from the same scan report the runtime uses —
no hardcoded fixture numbers.
"""
from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot import provider_health
from backend.copilot.guardrails import MOJIBAKE_RE, repair_mojibake
from backend.copilot.llm_client import LLMError
from backend.copilot.service import (
    _is_evidence_sensitive_question,
    handle_chat,
)
from backend.copilot.severity import bare_severity_followup, is_severity_breakdown_request
from backend.copilot.structured_queries import count_findings
from backend.security import Principal
from backend.store import read_scan_report, save_scan_history

# Fixture mix seeded per test tenant — expected counts are still computed
# dynamically from the stored report, never hardcoded in assertions.
_FIXTURE_FILES = (
    ("secrets.yaml", "CRITICAL", 99, "password"),
    ("keys.json", "CRITICAL", 95, "private_key"),
    ("hr_payroll.xlsx", "HIGH", 82, "ml_hr_context"),
    ("contacts.csv", "HIGH", 78, "email"),
    ("invoices.docx", "HIGH", 74, "ml_finance_context"),
    ("phones.txt", "MEDIUM", 55, "phone_number"),
    ("notes.md", "LOW", 20, "confidential_keyword"),
)


def _seed_scan(tenant_id: str, scan_id: str = "scan-rq-001") -> None:
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-07-01T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(_FIXTURE_FILES), "critical": 2, "high": 3, "medium": 1, "low": 1},
            "files": [
                {
                    "path": f"C:/Data/{name}",
                    "name": name,
                    "source": "local",
                    "findings": [{"type": risk_type, "risk": severity, "description": "Finding", "count": 1}],
                    "permissions": {"score": 0, "issues": []},
                    "risk": {"score": score, "level": severity, "reasons": ["Detected"], "dlp_recommendations": [], "remediation": {"actions": ["Review"]}},
                }
                for name, severity, score, risk_type in _FIXTURE_FILES
            ],
        },
    )

_AZ_FALLBACK_FRAGMENTS = (
    "Cavabı Azərbaycan dilində",
    "təhlükəsiz şəkildə davam",
    "dəqiqləşdirin",
    "tapıntı kontekstindən",
    "Bunu dəqiqləşdirim",
    "Salam",
)


def _run(coro):
    return asyncio.run(coro)


class _CopilotTurnHarness(unittest.TestCase):
    def setUp(self):
        provider_health.reset()
        self._n = 0

    def tearDown(self):
        provider_health.reset()

    def _principal(self, seed: bool = False):
        self._n += 1
        principal = Principal(f"rq-user-{id(self)}-{self._n}", "viewer", f"rq-tenant-{id(self)}-{self._n}")
        if seed:
            _seed_scan(principal.tenant_id)
        return principal

    def _chat(self, message, conv, principal):
        down = AsyncMock(side_effect=LLMError("provider down"))
        with patch("backend.copilot.service.call_ollama", new=down), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=down):
            return _run(handle_chat(message, principal, conv, None))

    def _expected_counts(self, principal):
        report = read_scan_report(principal.tenant_id, None)
        if not isinstance(report, dict):
            self.skipTest("no scan report fixture available")
        counts = {}
        for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
            counts[sev] = int(count_findings(report, severity=sev).get("count") or 0)
        return counts

    def _assert_no_az_fallback(self, answer):
        for fragment in _AZ_FALLBACK_FRAGMENTS:
            self.assertNotIn(fragment, answer or "", f"Azerbaijani fallback leaked: {fragment!r}")

    def _assert_no_mojibake(self, answer):
        self.assertIsNone(MOJIBAKE_RE.search(answer or ""), f"mojibake in answer: {answer!r}")


class EnglishStaysEnglish(_CopilotTurnHarness):
    def test_ambiguous_english_followup_stays_english(self):
        p = self._principal()
        conv = "rq-lang-1"
        self._chat("how many alerts exist in the system", conv, p)
        r = self._chat("no i mean diffrently but go ahead", conv, p)
        self.assertEqual(r.language, "en")
        self._assert_no_az_fallback(r.answer)
        self._assert_no_mojibake(r.answer)

    def test_ambiguous_english_meta_stays_english(self):
        p = self._principal()
        conv = "rq-lang-2"
        self._chat("how many low alert exists", conv, p)
        r = self._chat("u can say why i didnt?", conv, p)
        self.assertEqual(r.language, "en")
        self._assert_no_az_fallback(r.answer)
        self._assert_no_mojibake(r.answer)

    def test_azerbaijani_greeting_still_azerbaijani_and_clean(self):
        p = self._principal()
        r = self._chat("salam", "rq-lang-3", p)
        self.assertEqual(r.language, "az")
        self._assert_no_mojibake(r.answer)


class SeverityBreakdownEvidence(_CopilotTurnHarness):
    def test_divide_by_severity_routes_to_distribution_with_real_counts(self):
        p = self._principal(seed=True)
        conv = "rq-dist-1"
        counts = self._expected_counts(p)
        self._chat("how many alerts exist in the system", conv, p)
        r = self._chat("divide base on severity", conv, p)
        self.assertEqual(r.task_type, "severity_distribution")
        self.assertTrue(r.tools_used, "severity breakdown must use an evidence tool")
        for sev, value in counts.items():
            self.assertIn(f"{sev}: {value}", r.answer, f"breakdown must show real {sev} count")
        self._assert_no_mojibake(r.answer)

    def test_breakdown_phrasings_route_to_distribution(self):
        for phrasing in (
            "divide base on severity",
            "break it down by severity",
            "split the findings by severity",
            "severity breakdown please",
            "group alerts by severity",
        ):
            self.assertTrue(is_severity_breakdown_request(phrasing), phrasing)

    def test_definitional_question_is_not_breakdown(self):
        self.assertFalse(is_severity_breakdown_request("what is severity"))
        self.assertFalse(is_severity_breakdown_request("hello"))


class ShortSeverityFollowup(_CopilotTurnHarness):
    def test_low_question_uses_count_context(self):
        p = self._principal(seed=True)
        conv = "rq-follow-1"
        counts = self._expected_counts(p)
        first = self._chat("how many medium alerts exists", conv, p)
        self.assertIn(str(counts["MEDIUM"]), first.answer)
        r = self._chat("low?", conv, p)
        self.assertEqual(r.task_type, "severity_count")
        self.assertIn(str(counts["LOW"]), r.answer)
        self.assertIn("LOW", r.answer)
        self.assertTrue(r.tools_used, "follow-up count must be evidence-backed")
        self._assert_no_mojibake(r.answer)

    def test_bare_severity_parser(self):
        self.assertEqual(bare_severity_followup("low"), "LOW")
        self.assertEqual(bare_severity_followup("low?"), "LOW")
        self.assertEqual(bare_severity_followup("and high"), "HIGH")
        self.assertEqual(bare_severity_followup("what about medium"), "MEDIUM")
        self.assertEqual(bare_severity_followup("critical?"), "CRITICAL")
        self.assertIsNone(bare_severity_followup("low disk space on server"))
        self.assertIsNone(bare_severity_followup("show me high findings with secrets"))


class CorrectionRecovery(_CopilotTurnHarness):
    def test_wrong_breakdown_complaint_returns_evidence_correction(self):
        p = self._principal(seed=True)
        conv = "rq-corr-1"
        counts = self._expected_counts(p)
        message = (
            "also you gave information like that: Here's a breakdown of alerts by severity: "
            "High-risk: 3 Medium-risk: 12 Low-risk: 25 but that is incorrect"
        )
        r = self._chat(message, conv, p)
        self.assertEqual(r.task_type, "complaint_about_wrong_route")
        for sev, value in counts.items():
            self.assertIn(f"{sev}: {value}", r.answer, f"correction must show real {sev} count")
        # It must not repeat the user's wrong numbers as facts.
        self.assertNotIn("Medium-risk: 12", r.answer)
        self._assert_no_mojibake(r.answer)

    def test_why_medium_list_is_meta_not_another_list(self):
        p = self._principal()
        conv = "rq-corr-2"
        self._chat("how many medium alerts exists", conv, p)
        r = self._chat("why u give medium alerts lists?", conv, p)
        self.assertIn(r.task_type, {"why_previous_answer", "complaint_about_wrong_route"})
        # No numbered findings list in the meta answer.
        self.assertNotRegex(r.answer or "", r"(?m)^\s*\d+\.\s+.+MEDIUM")
        self._assert_no_mojibake(r.answer)


class EvidenceGuard(_CopilotTurnHarness):
    def test_evidence_sensitive_detector(self):
        self.assertTrue(_is_evidence_sensitive_question("divide base on severity"))
        self.assertTrue(_is_evidence_sensitive_question("how many alerts exist in the system"))
        self.assertTrue(_is_evidence_sensitive_question("show the findings breakdown"))
        self.assertFalse(_is_evidence_sensitive_question("what is severity"))
        self.assertFalse(_is_evidence_sensitive_question("hello"))
        self.assertFalse(_is_evidence_sensitive_question("no i mean diffrently but go ahead"))

    def test_counts_answers_never_come_from_provider_final(self):
        """With the provider hard-down, count/breakdown answers must still carry
        real numbers — proof they come from evidence, not the model."""
        p = self._principal(seed=True)
        conv = "rq-guard-1"
        counts = self._expected_counts(p)
        total = sum(counts.values())
        r = self._chat("how many alerts exist in the system", conv, p)
        self.assertIn(str(total), r.answer)
        r2 = self._chat("divide base on severity", conv, p)
        shown = [int(v) for v in __import__("re").findall(r"(?:CRITICAL|HIGH|MEDIUM|LOW):\s*(\d+)", r2.answer)]
        self.assertEqual(sum(shown), total, "severity breakdown must sum to the total finding count")


class MojibakeGuard(unittest.TestCase):
    def test_repairs_single_encoding_corruption(self):
        broken = "Salam! Buyur, bu gÃ¼n hansÄ± DSPM riskini aÃ§aq?"
        self.assertEqual(repair_mojibake(broken), "Salam! Buyur, bu gün hansı DSPM riskini açaq?")

    def test_repairs_double_encoding_corruption(self):
        original = "tapıntı üzrə davam edə bilərik"
        broken = original.encode("utf-8").decode("cp1252", errors="strict")
        self.assertEqual(repair_mojibake(broken), original)

    def test_clean_azerbaijani_untouched(self):
        clean = "Salam, buradayam. Hansı riskə baxaq? DSPM üzrə kömək edirəm."
        self.assertEqual(repair_mojibake(clean), clean)

    def test_clean_english_untouched(self):
        clean = "I can help you understand DSPM scan results and prioritize risky files."
        self.assertEqual(repair_mojibake(clean), clean)


class PolishGateLanguage(unittest.TestCase):
    def test_safe_fallback_is_english_for_english_route(self):
        from backend.copilot.conversation_polish import validate_final_answer

        decision = validate_final_answer(
            message="no i mean diffrently but go ahead",
            answer="Azerbaijani answer: something went wrong internally",
            language="en",
            metadata={},
            session_state={},
            task_type="general",
            intent="unclear",
        )
        self.assertNotIn("Azərbaycan", decision.answer)
        self.assertNotIn("təhlükəsiz", decision.answer)

    def test_safe_fallback_stays_azerbaijani_for_azerbaijani_route(self):
        from backend.copilot.conversation_polish import validate_final_answer

        decision = validate_final_answer(
            message="salam bu nədir",
            answer="Azerbaijani answer: internal marker",
            language="az",
            metadata={},
            session_state={},
            task_type="general",
            intent="unclear",
        )
        self.assertNotIn("Azerbaijani answer:", decision.answer)


if __name__ == "__main__":
    unittest.main()
