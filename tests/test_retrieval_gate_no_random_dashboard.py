"""Tests that the retrieval gate prevents random dashboard usage for non-DSPM intents."""
from __future__ import annotations

import unittest

from backend.copilot.intent_router import route_message


RETRIEVAL_FORBIDDEN_INPUTS = [
    # Arithmetic
    ("5+5", "simple_arithmetic"),
    ("20/4", "simple_arithmetic"),
    ("10 - 3", "simple_arithmetic"),
    ("2*7", "simple_arithmetic"),
    ("5 üstəgəl 5", "simple_arithmetic"),
    ("5 plus 5", "simple_arithmetic"),
    # Greeting
    ("salam", "greeting"),
    ("hi", "greeting"),
    ("hello", "greeting"),
    # Capability
    ("what can you do", "capability"),
    ("nələr edəbilirsən", "capability"),
]
# Note: "niyə belə cavab verdin?" routes to "legacy" in the current router
# because there is no Azerbaijani complaint pattern for that phrasing yet.
# It is tracked as a known gap (see docs/general_question_and_retrieval_gate_fix.md).


class TestRetrievalGateForForbiddenIntents(unittest.TestCase):
    """retrieval_allowed must be False for non-DSPM intents."""

    def test_retrieval_forbidden_for_listed_inputs(self):
        for user_input, expected_intent in RETRIEVAL_FORBIDDEN_INPUTS:
            with self.subTest(user_input=user_input):
                route = route_message(user_input)
                self.assertEqual(
                    route.intent, expected_intent,
                    f"Expected intent {expected_intent!r} for {user_input!r}, got {route.intent!r}",
                )
                self.assertFalse(
                    route.retrieval_allowed,
                    f"retrieval_allowed must be False for {user_input!r} (intent={route.intent})",
                )

    def test_provider_forbidden_for_arithmetic(self):
        for user_input, expected_intent in RETRIEVAL_FORBIDDEN_INPUTS:
            if expected_intent == "simple_arithmetic":
                with self.subTest(user_input=user_input):
                    route = route_message(user_input)
                    self.assertFalse(
                        route.provider_allowed,
                        f"provider_allowed must be False for arithmetic: {user_input!r}",
                    )


class TestRetrievalAllowedForDspmIntents(unittest.TestCase):
    """retrieval_allowed must remain True for DSPM-specific questions."""

    DSPM_INPUTS = [
        "neçə ədəd medium tapıntı var?",
        "show 3 critical findings",
        "give me the posture score",
        "compare the last 2 scans",
    ]

    def test_dspm_intents_allow_retrieval(self):
        for user_input in self.DSPM_INPUTS:
            with self.subTest(user_input=user_input):
                route = route_message(user_input)
                self.assertNotEqual(
                    route.intent,
                    "simple_arithmetic",
                    f"DSPM query should not be arithmetic: {user_input!r}",
                )
                # For DSPM queries, retrieval OR structured query must be enabled
                self.assertTrue(
                    route.retrieval_allowed or route.needs_structured_query,
                    f"DSPM query must enable retrieval or structured query: {user_input!r}",
                )


class TestArithmeticSelectedItemGuard(unittest.TestCase):
    """Arithmetic after showing a finding list must not use selected finding context."""

    def test_5_plus_5_after_finding_list(self):
        # Simulate session context with a previous finding
        context = {
            "last_shown_items": [
                {"index": 1, "name": "release_secret_data_008.yaml", "severity": "CRITICAL", "risk_score": 95}
            ],
            "current_item": {"name": "release_secret_data_008.yaml"},
            "last_intent": "critical_findings",
        }
        route = route_message("5+5", context=context)
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertFalse(route.retrieval_allowed)
        self.assertFalse(route.provider_allowed)
        self.assertEqual(route.entities.get("arithmetic_result"), 10.0)


if __name__ == "__main__":
    unittest.main()
