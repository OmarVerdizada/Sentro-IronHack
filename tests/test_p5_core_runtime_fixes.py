"""P5 core runtime fixes: EvidenceSensitive classifier, detector
consolidation, and the CorrectionController.

Product invariants covered:

- Provider-final can never answer DSPM factual/evidence-sensitive questions
  without evidence — proven by poisoning the mocked provider with invented
  numbers and asserting they never reach the final answer.
- Explanation-style fact assertions ("why is this high?", "is this
  critical?") and short contextual follow-ups after an evidence answer are
  classified evidence-sensitive.
- Correction/severity detection is consolidated: all runtime surfaces agree
  because they delegate to the same single-source module.
- Corrections resolve to a typed CorrectionType, record the rejected route in
  session state, and do not repeat the rejected route.
- Language corrections resolve the requested language (English-first product,
  no language privileged).
"""
from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot import correction_controller, correction_detection, provider_health, route_dispatcher
from backend.copilot.correction_controller import CorrectionType
from backend.copilot.evidence_sensitivity import classify_evidence_sensitivity, is_evidence_sensitive
from backend.copilot.language import analyze_message
from backend.copilot.planner import (
    _is_count_conflict_question,
    _is_why_previous_answer_question,
    _is_wrong_route_complaint,
    heuristic_plan,
)
from backend.copilot.service import (
    _detect_complaint_about_wrong_route,
    _detect_count_conflict_explanation,
    _detect_why_previous_answer,
    handle_chat,
)
from backend.copilot.severity import mentioned_severities
from backend.copilot.structured_queries import count_findings
from backend.security import Principal
from backend.store import read_scan_report, save_scan_history

_FIXTURE_FILES = (
    ("secrets.yaml", "CRITICAL", 99, "password"),
    ("keys.json", "CRITICAL", 95, "private_key"),
    ("hr_payroll.xlsx", "HIGH", 82, "ml_hr_context"),
    ("contacts.csv", "HIGH", 78, "email"),
    ("invoices.docx", "HIGH", 74, "ml_finance_context"),
    ("phones.txt", "MEDIUM", 55, "phone_number"),
    ("notes.md", "LOW", 20, "confidential_keyword"),
)

# Numbers the poisoned provider tries to smuggle into answers. They must never
# appear in a final answer for an evidence-sensitive question.
_POISON_ANSWER = "Sure! You have High: 4713, Medium: 8121, Low: 9345 alerts right now."
_POISON_TOKENS = ("4713", "8121", "9345")


def _seed_scan(tenant_id: str, scan_id: str = "scan-p5-001") -> None:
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


def _run(coro):
    return asyncio.run(coro)


class _P5Harness(unittest.TestCase):
    def setUp(self):
        provider_health.reset()
        self._n = 0

    def tearDown(self):
        provider_health.reset()

    def _principal(self, seed: bool = True):
        self._n += 1
        principal = Principal(f"p5-user-{id(self)}-{self._n}", "viewer", f"p5-tenant-{id(self)}-{self._n}")
        if seed:
            _seed_scan(principal.tenant_id)
        return principal

    def _chat_poisoned(self, message, conv, principal):
        """Run a turn with the provider mocked to RETURN invented numbers.
        If any provider-final path answers an evidence question, the poison
        tokens leak into the final answer and the assertion fails."""
        poisoned = AsyncMock(return_value=_POISON_ANSWER)
        with patch("backend.copilot.service.call_ollama", new=poisoned), \
             patch("backend.copilot.llm_client.call_ollama", new=poisoned), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=poisoned):
            return _run(handle_chat(message, principal, conv, None))

    def _expected_counts(self, principal):
        report = read_scan_report(principal.tenant_id, None)
        if not isinstance(report, dict):
            self.skipTest("no scan report fixture available")
        return {sev: int(count_findings(report, severity=sev).get("count") or 0) for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}

    def _assert_no_poison(self, answer):
        for token in _POISON_TOKENS:
            self.assertNotIn(token, answer or "", f"provider-invented number leaked into answer: {answer!r}")


class EvidenceSensitiveClassifierTests(unittest.TestCase):
    """The first-class classifier: quantity, fact-assertion, and context."""

    def test_quantity_questions_require_evidence(self):
        for message in (
            "divide base on severity",
            "how many alerts exist in the system",
            "show the findings breakdown",
            "list the critical findings",
        ):
            self.assertTrue(is_evidence_sensitive(message), message)

    def test_definitional_and_social_are_exempt(self):
        for message in ("what is severity", "hello", "no i mean diffrently but go ahead", "thanks a lot"):
            self.assertFalse(is_evidence_sensitive(message), message)

    def test_fact_assertion_questions_require_evidence(self):
        for message in (
            "why is this high?",
            "why was that finding classified as medium",
            "is this critical?",
            "why did it classify this as medium?",
            "how risky is our environment right now",
            "give me the security posture rundown",
        ):
            decision = classify_evidence_sensitivity(message)
            self.assertTrue(decision.required, message)

    def test_generic_adjective_uses_stay_exempt(self):
        for message in (
            "why is encryption important for high security environments",
            "what makes a good security policy",
        ):
            self.assertFalse(is_evidence_sensitive(message), message)

    def test_short_followup_inherits_evidence_context(self):
        state = {"last_answer_type": "severity_count", "last_count_scope_severities": ["MEDIUM"]}
        for message in ("and the rest?", "why?", "what about the others"):
            self.assertTrue(is_evidence_sensitive(message, state), message)

    def test_short_followup_without_context_is_exempt(self):
        for message in ("and the rest?", "why?"):
            self.assertFalse(is_evidence_sensitive(message, {}), message)
        self.assertFalse(is_evidence_sensitive("and the rest?", None))


class EvidenceGateRuntimeTests(_P5Harness):
    """Provider-final can never invent DSPM facts — poisoned-provider proof."""

    def test_fact_assertion_question_never_gets_provider_numbers(self):
        p = self._principal()
        for i, message in enumerate(("why is this high?", "is this critical?", "how risky is our environment right now")):
            r = self._chat_poisoned(message, f"p5-gate-{i}", p)
            self._assert_no_poison(r.answer)

    def test_contextual_followup_after_count_stays_evidence_backed(self):
        p = self._principal()
        conv = "p5-gate-follow"
        counts = self._expected_counts(p)
        first = self._chat_poisoned("how many medium alerts exists", conv, p)
        self.assertIn(str(counts["MEDIUM"]), first.answer)
        self._assert_no_poison(first.answer)
        r = self._chat_poisoned("and the rest?", conv, p)
        self._assert_no_poison(r.answer)

    def test_quantity_question_still_evidence_backed(self):
        p = self._principal()
        counts = self._expected_counts(p)
        total = sum(counts.values())
        r = self._chat_poisoned("how many alerts exist in the system", "p5-gate-q", p)
        self.assertIn(str(total), r.answer)
        self._assert_no_poison(r.answer)


class DetectorConsolidationTests(unittest.TestCase):
    """All runtime surfaces delegate to the single-source detectors."""

    _MATRIX = (
        "why did you say 25 medium?",
        "why u give medium alerts lists?",
        "i didnt ask for that",
        "that is incorrect",
        "ne elaqe",
        "hello there",
        "how many critical alerts",
    )

    def test_wrong_route_detection_agrees_across_surfaces(self):
        for message in self._MATRIX:
            expected = correction_detection.detect_wrong_route_complaint(message)
            self.assertEqual(_detect_complaint_about_wrong_route(message), expected, message)
            self.assertEqual(route_dispatcher.detect_wrong_route_complaint(message), expected, message)
            self.assertEqual(_is_wrong_route_complaint(message, ""), expected, message)

    def test_count_conflict_detection_agrees_across_surfaces(self):
        for message in self._MATRIX:
            expected = correction_detection.detect_count_conflict_explanation(message)
            self.assertEqual(_detect_count_conflict_explanation(message), expected, message)
            self.assertEqual(route_dispatcher.detect_count_conflict_explanation(message), expected, message)
            self.assertEqual(_is_count_conflict_question(message, ""), expected, message)

    def test_why_previous_detection_agrees_across_surfaces(self):
        for message in self._MATRIX:
            expected = correction_detection.detect_why_previous_answer(message)
            self.assertEqual(_detect_why_previous_answer(message), expected, message)
            self.assertEqual(route_dispatcher.detect_why_previous_answer(message), expected, message)
            self.assertEqual(_is_why_previous_answer_question(message, ""), expected, message)

    def test_dispatcher_now_catches_incorrect_family(self):
        # Previously only service/planner caught "that is incorrect"; the
        # dispatcher list had drifted. The union closes the gap.
        self.assertTrue(route_dispatcher.detect_wrong_route_complaint("that is incorrect"))

    def test_mentioned_severities_single_source(self):
        self.assertEqual(mentioned_severities("critical and low stuff"), {"CRITICAL", "LOW"})
        self.assertEqual(mentioned_severities("high", "orta problem"), {"HIGH", "MEDIUM"})
        self.assertEqual(mentioned_severities("nothing here"), set())


class CorrectionControllerTests(unittest.TestCase):
    def test_wrong_route_correction_captures_rejected_route(self):
        decision = correction_controller.resolve_correction(
            "i didnt ask for that",
            {"last_task_type": "critical_finding_details"},
        )
        self.assertIsNotNone(decision)
        self.assertEqual(decision.correction_type, CorrectionType.WRONG_ROUTE)
        self.assertEqual(decision.rejected_route, "critical_finding_details")
        self.assertTrue(decision.clear_selected_finding)
        self.assertFalse(decision.needs_evidence_recheck)

    def test_wrong_fact_correction_requires_evidence_recheck(self):
        decision = correction_controller.resolve_correction(
            "you said High: 3 Medium: 12 Low: 25 but that is incorrect",
            {"last_task_type": "severity_distribution"},
        )
        self.assertEqual(decision.correction_type, CorrectionType.WRONG_FACT)
        self.assertTrue(decision.needs_evidence_recheck)
        self.assertEqual(decision.rejected_route, "severity_distribution")

    def test_count_conflict_and_meta_why(self):
        cc = correction_controller.resolve_correction("why did you say 25?", {"last_task_type": "severity_count"})
        self.assertEqual(cc.correction_type, CorrectionType.COUNT_CONFLICT)
        meta = correction_controller.resolve_correction("why u give medium alerts lists?", {})
        self.assertEqual(meta.correction_type, CorrectionType.META_WHY)

    def test_language_correction_resolves_requested_language(self):
        decision = correction_controller.resolve_correction("why are you writing in azerbaijani? answer in english", {})
        self.assertEqual(decision.correction_type, CorrectionType.WRONG_LANGUAGE)
        self.assertEqual(decision.requested_language, "en")

    def test_non_corrections_return_none(self):
        for message in ("hello", "how many critical alerts", "show me a random finding"):
            self.assertIsNone(correction_controller.resolve_correction(message, {}), message)

    def test_state_effects_record_rejected_route_and_correction(self):
        decision = correction_controller.resolve_correction(
            "i didnt ask for that", {"last_task_type": "critical_finding_details"}
        )
        effects = correction_controller.correction_state_effects(decision, "i didnt ask for that")
        self.assertEqual(effects["last_failed_route"], "critical_finding_details")
        self.assertEqual(effects["last_user_correction"], "i didnt ask for that")
        self.assertEqual(correction_controller.correction_state_effects(None, "x"), {})


class RejectedRouteNotRepeatedTests(unittest.TestCase):
    """The planner consults the rejected-route memory: an ambiguous details
    follow-up must not re-select the rejected selected-finding route."""

    _CONTEXT_ITEM = {"name": "secrets.yaml", "severity": "CRITICAL", "risk_score": 99}

    def test_ambiguous_details_after_rejected_selected_route_clarifies(self):
        context = {"current_item": self._CONTEXT_ITEM, "last_failed_route": "critical_finding_details"}
        plan = heuristic_plan("give me details", analyze_message("give me details"), context)
        self.assertEqual(plan.task_type, "clarification")

    def test_details_without_rejection_still_use_selected_finding(self):
        context = {"current_item": self._CONTEXT_ITEM}
        plan = heuristic_plan("give me details", analyze_message("give me details"), context)
        self.assertEqual(plan.task_type, "critical_finding_details")

    def test_explicit_reference_overrides_rejection(self):
        context = {"current_item": self._CONTEXT_ITEM, "last_failed_route": "critical_finding_details"}
        plan = heuristic_plan(
            "explain this finding in detail",
            analyze_message("explain this finding in detail"),
            context,
        )
        self.assertNotEqual(plan.task_type, "clarification")


class CorrectionRuntimeRegressionTests(_P5Harness):
    """Real-transcript regression: corrections acknowledged, evidence
    re-checked, rejected route recorded, wrong numbers never repeated."""

    def test_wrong_fact_complaint_gets_evidence_correction_not_poison(self):
        p = self._principal()
        conv = "p5-corr-1"
        counts = self._expected_counts(p)
        r = self._chat_poisoned(
            "you gave High-risk: 3 Medium-risk: 12 Low-risk: 25 but that is incorrect",
            conv,
            p,
        )
        self.assertEqual(r.task_type, "complaint_about_wrong_route")
        for sev, value in counts.items():
            self.assertIn(f"{sev}: {value}", r.answer, f"correction must show real {sev} count")
        self._assert_no_poison(r.answer)
        self.assertNotIn("Medium-risk: 12", r.answer)

    def test_why_list_complaint_does_not_repeat_list(self):
        p = self._principal()
        conv = "p5-corr-2"
        self._chat_poisoned("how many medium alerts exists", conv, p)
        r = self._chat_poisoned("why u give medium alerts lists?", conv, p)
        self.assertIn(r.task_type, {"why_previous_answer", "complaint_about_wrong_route"})
        self.assertNotRegex(r.answer or "", r"(?m)^\s*\d+\.\s+.+MEDIUM")
        self._assert_no_poison(r.answer)

    def test_language_correction_stays_english_first(self):
        p = self._principal(seed=False)
        r = self._chat_poisoned("why are you writing in azerbaijani? answer in english", "p5-corr-3", p)
        self.assertEqual(r.language, "en")
        self._assert_no_poison(r.answer)


if __name__ == "__main__":
    unittest.main()
