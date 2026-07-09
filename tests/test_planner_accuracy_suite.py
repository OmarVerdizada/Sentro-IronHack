from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot.language import analyze_message
from backend.copilot.planner import (
    PLANNER_ALLOWED_TOOLS,
    heuristic_plan,
    plan_request,
    should_use_ai_planner,
    validate_structured_planner_decision,
)
from backend.copilot.service import handle_chat
from tests.golden.harness import latest_audit, setup_golden_tenant


def _run(coro):
    return asyncio.run(coro)


def _provider_patches():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


class PlannerAccuracySuiteTests(unittest.TestCase):
    def test_deterministic_routes_do_not_call_provider_planner(self):
        principal, conv_id = setup_golden_tenant("planner-fast-paths")
        deterministic_messages = [
            "salam",
            "necəsən",
            "5+5",
            "nələr edəbilirsən?",
            "neçə medium və low tapıntı var?",
            "show 3 critical findings",
            "full link ver",
            "boş verək",
            "önçük nədir?",
            "niyə ingilis dilində yazdın?",
        ]

        for index, message in enumerate(deterministic_messages, start=1):
            with self.subTest(message=message):
                p1, p2, p3 = _provider_patches()
                with p1, p2, p3:
                    response = _run(handle_chat(message, principal, f"{conv_id}-{index}", None, selected_language="az"))
                audit = latest_audit(principal)
                self.assertFalse(audit.get("provider_planning_called"), audit)
                self.assertFalse(audit.get("provider_final_called"), audit)
                self.assertEqual(audit.get("provider_call_count"), 0, audit)
                self.assertIsNotNone(response.answer)

                heuristic = heuristic_plan(message, analyze_message(message), {})
                self.assertFalse(
                    should_use_ai_planner(message, heuristic, {}, None),
                    f"{message!r} should stay deterministic, got {heuristic}",
                )

    def test_ambiguous_compound_structured_decisions_are_allowlist_safe(self):
        examples = [
            (
                "mənə riskləri müqayisə edib manager üçün qısa summary ver",
                {
                    "intent": "dashboard_summary",
                    "confidence": 0.82,
                    "response_language": "az",
                    "needs_dspm_evidence": True,
                    "allowed_tools": ["get_scan_report", "get_severity_distribution"],
                    "renderer": "manager_summary",
                    "provider_final_allowed": False,
                },
            ),
            (
                "bu scan ilə əvvəlkini müqayisə et və fix-first plan ver",
                {
                    "intent": "dashboard_summary",
                    "confidence": 0.86,
                    "response_language": "az",
                    "needs_dspm_evidence": True,
                    "allowed_tools": ["compare_scans", "get_scan_history"],
                    "renderer": "scan_delta_fix_first",
                    "provider_final_allowed": False,
                },
            ),
            (
                "critical riskləri prioritetləşdir və technical remediation hazırla",
                {
                    "intent": "list_plus_remediation",
                    "confidence": 0.9,
                    "response_language": "az",
                    "severity": "CRITICAL",
                    "limit": 5,
                    "selection_mode": "top",
                    "needs_dspm_evidence": True,
                    "needs_step_by_step": True,
                    "allowed_tools": ["get_findings_by_severity"],
                    "renderer": "technical_remediation",
                    "provider_final_allowed": False,
                },
            ),
        ]

        for message, decision in examples:
            with self.subTest(message=message):
                result = validate_structured_planner_decision(decision)
                self.assertTrue(result.ok, result.rejection_reason)
                self.assertIsNotNone(result.decision)
                self.assertFalse(result.decision.provider_final_allowed)
                self.assertTrue(set(result.decision.allowed_tools).issubset(PLANNER_ALLOWED_TOOLS))

    def test_unsafe_planner_tools_are_rejected(self):
        for tool in ("shell", "git", "file_read", "browser", "code_exec", "mcp"):
            with self.subTest(tool=tool):
                result = validate_structured_planner_decision(
                    {
                        "intent": "finding_list",
                        "confidence": 0.9,
                        "needs_dspm_evidence": True,
                        "allowed_tools": [tool],
                        "provider_final_allowed": False,
                    }
                )
                self.assertFalse(result.ok)
                self.assertTrue(result.rejected)
                self.assertIn("unsupported_tool", result.rejection_reason or "")

    def test_raw_count_and_list_facts_cannot_be_provider_final(self):
        raw_fact_decisions = [
            {
                "intent": "severity_count",
                "confidence": 0.94,
                "severity": "CRITICAL",
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_severity_distribution"],
                "provider_final_allowed": True,
            },
            {
                "intent": "finding_list",
                "confidence": 0.94,
                "severity": "HIGH",
                "limit": 3,
                "needs_dspm_evidence": True,
                "allowed_tools": ["get_findings_by_severity"],
                "provider_final_allowed": True,
            },
        ]

        for decision in raw_fact_decisions:
            with self.subTest(intent=decision["intent"]):
                result = validate_structured_planner_decision(decision)
                self.assertTrue(result.ok, result.rejection_reason)
                self.assertFalse(result.decision.provider_final_allowed)
                self.assertTrue(result.decision.needs_dspm_evidence)

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))):
            count_plan = _run(plan_request("how many critical findings", {}))
            list_plan = _run(plan_request("show 3 high findings", {}))

        self.assertFalse(count_plan.provider_planning_called)
        self.assertFalse(count_plan.requires_llm_final_answer)
        self.assertIn(count_plan.task_type, {"severity_count", "severity_distribution"})
        self.assertFalse(list_plan.provider_planning_called)
        self.assertFalse(list_plan.requires_llm_final_answer)
        self.assertIn(list_plan.task_type, {"severity_findings_list", "critical_findings_list"})

    def test_low_confidence_decision_clarifies_without_provider_final(self):
        low_confidence = {
            "intent": "unknown_low_confidence",
            "confidence": 0.2,
            "response_language": "az",
            "needs_dspm_evidence": False,
            "allowed_tools": [],
            "provider_final_allowed": True,
            "clarifying_question": "Zəhmət olmasa dəqiqləşdirin: say, siyahı, yoxsa remediation?",
        }
        result = validate_structured_planner_decision(low_confidence)
        self.assertTrue(result.ok, result.rejection_reason)
        self.assertFalse(result.decision.needs_dspm_evidence)
        self.assertFalse(result.decision.provider_final_allowed)

        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(low_confidence))):
            plan = _run(plan_request("başqa biri üçün yəni", {}))

        self.assertEqual(plan.task_type, "clarification")
        self.assertFalse(plan.requires_evidence)
        self.assertFalse(plan.requires_llm_final_answer)
        self.assertFalse(plan.provider_final_allowed)
        self.assertIn("clarifying_question", plan.plan_fixup or {})


if __name__ == "__main__":
    unittest.main()
