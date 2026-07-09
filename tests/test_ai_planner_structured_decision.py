from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot.language import analyze_message
from backend.copilot.planner import heuristic_plan, plan_request, should_use_ai_planner


HIGH_CONTEXT = {
    "last_result_type": "high_findings",
    "last_shown_items": [
        {"index": 1, "name": "secret-a.yaml", "severity": "HIGH", "risk_score": 88}
    ],
}


def _run(coro):
    return asyncio.run(coro)


class StructuredAiPlannerDecisionTests(unittest.TestCase):
    def test_compound_random_remediation_uses_deterministic_step_path(self):
        message = "random high alert çıxart və nələr etməliyəm step by step başa sal"
        planner_json = {
            "intent": "single_finding_step_by_step_remediation",
            "confidence": 0.92,
            "response_language": "az",
            "severity": "HIGH",
            "limit": 1,
            "selection_mode": "random",
            "needs_dspm_evidence": True,
            "needs_step_by_step": True,
            "allowed_tools": ["get_findings_by_severity"],
            "renderer": "step_by_step_remediation",
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))) as planner_call:
            plan = _run(plan_request(message, {}))

        self.assertFalse(planner_call.called)
        self.assertFalse(plan.provider_planning_called)
        self.assertFalse(plan.provider_planning_succeeded)
        self.assertEqual(plan.intent, "critical_findings")
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertTrue(plan.needs_step_by_step)
        self.assertTrue(plan.requires_evidence)
        self.assertFalse(plan.requires_llm_final_answer)

    def test_ai_planner_handles_negation_compound(self):
        message = "10 ədəd high vermə e random 1 ədəd high alert ver və nələr etməliyəm pillə pillə başa sal"
        planner_json = {
            "intent": "single_finding_step_by_step_remediation",
            "confidence": 0.91,
            "severity": "HIGH",
            "limit": 1,
            "selection_mode": "random",
            "needs_dspm_evidence": True,
            "needs_step_by_step": True,
            "allowed_tools": ["get_findings_by_severity"],
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))):
            plan = _run(plan_request(message, {}))

        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertTrue(plan.needs_step_by_step)
        self.assertNotEqual(plan.task_type, "severity_count")

    def test_one_eded_random_can_use_planner_with_context_severity(self):
        message = "1 ədəd random"
        planner_json = {
            "intent": "random_finding_sample",
            "confidence": 0.86,
            "severity": "HIGH",
            "limit": 1,
            "selection_mode": "random",
            "needs_dspm_evidence": True,
            "allowed_tools": ["get_findings_by_severity"],
            "provider_final_allowed": False,
        }
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=json.dumps(planner_json))):
            plan = _run(plan_request(message, HIGH_CONTEXT))

        self.assertTrue(plan.provider_planning_called)
        self.assertEqual(plan.task_type, "severity_findings_list")
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertEqual(plan.plan_fixup.get("severity") if plan.plan_fixup else None, "HIGH")

    def test_should_use_ai_planner_skips_single_finding_compound_and_clear_count(self):
        compound = "random high alert çıxart və nələr etməliyəm step by step başa sal"
        clear_count = "neçə ədəd medium tapıntı var?"
        compound_fallback = heuristic_plan(compound, analyze_message(compound), {})
        count_fallback = heuristic_plan(clear_count, analyze_message(clear_count), {})

        self.assertFalse(should_use_ai_planner(compound, compound_fallback, {}, None))
        self.assertFalse(should_use_ai_planner(clear_count, count_fallback, {}, None))


if __name__ == "__main__":
    unittest.main()
