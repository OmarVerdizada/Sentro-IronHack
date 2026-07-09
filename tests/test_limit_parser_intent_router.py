from __future__ import annotations

import unittest

from backend.copilot.intent_router import route_message
from backend.copilot.language import analyze_message
from backend.copilot.planner import heuristic_plan, parse_limit_with_negation, requested_limit


HIGH_CONTEXT = {
    "last_result_type": "high_findings",
    "last_shown_items": [
        {"index": 1, "name": "secret-a.yaml", "severity": "HIGH", "risk_score": 88}
    ],
}


class LimitParserIntentRouterTests(unittest.TestCase):
    def _plan(self, message: str, context: dict | None = None):
        return heuristic_plan(message, analyze_message(message), context)

    def assert_not_count(self, message: str, context: dict | None = None):
        route = route_message(message, context)
        plan = self._plan(message, context)
        self.assertNotEqual(route.intent, "count_findings", route)
        self.assertNotEqual(plan.task_type, "severity_count", plan)
        return route, plan

    def test_negation_limit_azerbaijani(self):
        message = "10 ədəd high vermə e random 1 ədəd high alert ver və nələr etməliyəm pillə pillə başa sal"
        result = parse_limit_with_negation(message)
        self.assertEqual(result.limit, 1)
        self.assertEqual(requested_limit(message), 1)
        route, plan = self.assert_not_count(message)
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(route.entities.get("severity"), "HIGH")
        self.assertTrue(route.entities.get("include_remediation"))
        self.assertEqual(route.entities.get("selection_mode"), "random")
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertEqual(plan.selection_mode, "random")
        self.assertTrue(plan.needs_step_by_step)

    def test_negation_limit_ascii_azerbaijani(self):
        message = "10 eded high verme random 1 eded high alert ver"
        result = parse_limit_with_negation(message)
        self.assertEqual(result.limit, 1)
        route, plan = self.assert_not_count(message)
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.task_type, "severity_findings_list")

    def test_english_negation(self):
        message = "not 10, give me 1 high alert"
        result = parse_limit_with_negation(message)
        self.assertEqual(result.limit, 1)
        route, plan = self.assert_not_count(message)
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.task_type, "severity_findings_list")

    def test_one_eded_random_uses_context_severity_not_count(self):
        route, plan = self.assert_not_count("1 ədəd random", HIGH_CONTEXT)
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(route.entities.get("selection_mode"), "random")
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertEqual(plan.task_type, "severity_findings_list")

    def test_random_one_eded_uses_context_severity_not_count(self):
        route, plan = self.assert_not_count("random 1 ədəd", HIGH_CONTEXT)
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(route.entities.get("selection_mode"), "random")
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.selection_mode, "random")
        self.assertEqual(plan.task_type, "severity_findings_list")

    def test_random_high_alert_step_by_step(self):
        message = "random high alert çıxart və nələr etməliyəm step by step başa sal"
        route, plan = self.assert_not_count(message)
        self.assertEqual(route.entities.get("severity"), "HIGH")
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertEqual(route.entities.get("selection_mode"), "random")
        self.assertTrue(route.entities.get("include_remediation"))
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertEqual(plan.selection_mode, "random")
        self.assertTrue(plan.needs_step_by_step)

    def test_one_high_finding_remediation(self):
        message = "deyirəm ki 1 ədəd high alert üçün nə etməliyəm başa sal pillə pillə"
        route, plan = self.assert_not_count(message)
        self.assertEqual(route.entities.get("severity"), "HIGH")
        self.assertEqual(route.entities.get("limit"), 1)
        self.assertTrue(route.entities.get("include_remediation"))
        self.assertEqual(plan.requested_limit, 1)
        self.assertEqual(plan.task_type, "list_plus_remediation")
        self.assertTrue(plan.needs_step_by_step)

    def test_count_query_still_count(self):
        route = route_message("neçə ədəd medium tapıntı var?")
        plan = self._plan("neçə ədəd medium tapıntı var?")
        self.assertEqual(route.intent, "count_findings")
        self.assertEqual(route.entities.get("severity"), "MEDIUM")
        self.assertEqual(plan.task_type, "severity_count")

    def test_english_count_still_count(self):
        route = route_message("how many critical alerts?")
        plan = self._plan("how many critical alerts?")
        self.assertEqual(route.intent, "count_findings")
        self.assertEqual(route.entities.get("severity"), "CRITICAL")
        self.assertEqual(plan.task_type, "severity_count")

    def test_general_numeric_questions_not_finding_limits(self):
        cases = [
            ("what is 2FA?", "general_non_dspm_question"),
            ("5+5", "simple_arithmetic"),
            ("PCI DSS requirement 3.4 nədir?", None),
        ]
        for message, expected_route in cases:
            with self.subTest(message=message):
                route = route_message(message)
                plan = self._plan(message)
                if expected_route is not None:
                    self.assertEqual(route.intent, expected_route)
                self.assertNotIn(route.intent, {"filter_findings", "count_findings"})
                self.assertNotIn(plan.task_type, {"severity_count", "severity_findings_list", "list_plus_remediation"})

    def test_existing_list_behavior_preserved(self):
        route = route_message("show 3 critical findings")
        plan = self._plan("show 3 critical findings")
        self.assertEqual(route.intent, "filter_findings")
        self.assertEqual(route.entities.get("severity"), "CRITICAL")
        self.assertEqual(route.entities.get("limit"), 3)
        self.assertEqual(plan.task_type, "critical_findings_list")
        self.assertEqual(plan.requested_limit, 3)

    def test_limit_cap_preserved(self):
        route = route_message("show 999 high findings")
        plan = self._plan("show 999 high findings")
        self.assertEqual(route.entities.get("limit"), 50)
        self.assertEqual(plan.requested_limit, 25)


if __name__ == "__main__":
    unittest.main()
