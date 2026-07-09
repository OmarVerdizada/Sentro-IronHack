from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot.planner import (
    StructuredPlannerDecision,
    plan_request,
    validate_structured_planner_decision,
)


def _run(coro):
    return asyncio.run(coro)


class AiPlannerValidationTests(unittest.TestCase):
    def test_unsafe_planner_tool_rejected(self):
        unsafe = {
            "intent": "finding_list",
            "confidence": 0.9,
            "needs_dspm_evidence": True,
            "allowed_tools": ["shell", "git_push", "read_all_files"],
            "provider_final_allowed": True,
        }

        result = validate_structured_planner_decision(unsafe)

        self.assertFalse(result.ok)
        self.assertTrue(result.rejected)
        self.assertIn("unsupported_tool", result.rejection_reason)
        self.assertIsNone(result.decision)

    def test_single_finding_step_path_bypasses_malformed_planner(self):
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value="{not valid json")):
            plan = _run(plan_request("random high alert çıxart və nələr etməliyəm step by step başa sal", {}))

        self.assertFalse(plan.provider_planning_called)
        self.assertFalse(plan.provider_planning_succeeded)
        self.assertIsNone(plan.provider_error)
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertNotEqual(plan.task_type, "severity_count")

    def test_low_confidence_result_routes_to_clarification(self):
        data = {
            "intent": "unknown_low_confidence",
            "confidence": 0.25,
            "response_language": "az",
            "needs_dspm_evidence": False,
            "allowed_tools": [],
            "clarifying_question": "Zəhmət olmasa dəqiqləşdirin: tapıntı siyahısı, say, yoxsa remediation istəyirsiniz?",
        }

        result = validate_structured_planner_decision(data)

        self.assertTrue(result.ok)
        self.assertIsInstance(result.decision, StructuredPlannerDecision)
        self.assertEqual(result.decision.intent, "unknown_low_confidence")
        self.assertEqual(result.decision.allowed_tools, [])
        self.assertFalse(result.decision.needs_dspm_evidence)

    def test_low_confidence_plan_does_not_request_retrieval(self):
        data = {
            "intent": "unknown_low_confidence",
            "confidence": 0.25,
            "response_language": "az",
            "needs_dspm_evidence": False,
            "allowed_tools": [],
            "clarifying_question": "Zəhmət olmasa dəqiqləşdirin: tapıntı siyahısı, say, yoxsa remediation istəyirsiniz?",
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=__import__("json").dumps(data))):
            plan = _run(plan_request("başqa biri üçün yəni", {}))

        self.assertEqual(plan.task_type, "clarification")
        self.assertFalse(plan.requires_evidence)
        self.assertFalse(plan.requires_llm_final_answer)
        self.assertIn("clarifying_question", plan.plan_fixup or {})

    def test_provider_final_allowed_defaults_false_for_dspm_evidence(self):
        data = {
            "intent": "finding_list",
            "confidence": 0.8,
            "severity": "HIGH",
            "limit": 3,
            "needs_dspm_evidence": True,
            "allowed_tools": ["get_findings_by_severity"],
        }

        result = validate_structured_planner_decision(data)

        self.assertTrue(result.ok)
        self.assertFalse(result.decision.provider_final_allowed)


if __name__ == "__main__":
    unittest.main()
