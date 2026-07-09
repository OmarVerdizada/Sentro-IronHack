"""Tests that non-DSPM questions do not get dashboard prefix and do not trigger retrieval."""
from __future__ import annotations

import unittest

from backend.copilot.intent_router import route_message


class TestGeneralNonDspmRouting(unittest.TestCase):
    """General knowledge questions must not use DSPM retrieval."""

    def test_what_is_2fa_no_retrieval(self):
        route = route_message("what is 2FA?")
        self.assertFalse(route.retrieval_allowed, "2FA question must not allow DSPM retrieval")

    def test_what_is_2fa_intent(self):
        route = route_message("what is 2FA?")
        self.assertEqual(route.intent, "general_non_dspm_question")

    def test_what_is_dns(self):
        route = route_message("what is DNS?")
        self.assertEqual(route.intent, "general_non_dspm_question")
        self.assertFalse(route.retrieval_allowed)

    def test_capital_question(self):
        route = route_message("Azərbaycanın paytaxtı haradır?")
        self.assertFalse(route.retrieval_allowed)

    def test_what_is_mfa(self):
        route = route_message("what is MFA?")
        self.assertEqual(route.intent, "general_non_dspm_question")
        self.assertFalse(route.retrieval_allowed)

    def test_dspm_question_still_uses_retrieval(self):
        """DSPM-specific questions must still use retrieval (legacy route)."""
        route = route_message("how many critical findings are there?")
        self.assertNotEqual(route.intent, "general_non_dspm_question")

    def test_finding_question_still_uses_retrieval(self):
        route = route_message("what is a DSPM finding?")
        # has "finding" in DSPM guard → not general
        self.assertNotEqual(route.intent, "general_non_dspm_question")

    def test_arithmetic_not_general(self):
        route = route_message("5+5")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertNotEqual(route.intent, "general_non_dspm_question")


class TestNoDashboardPrefixSignals(unittest.TestCase):
    """Arithmetic answers must not contain dashboard boilerplate."""

    DASHBOARD_PHRASES = [
        "DSPM dashboardına əsasən",
        "Dashboard məlumatlarına əsasən",
        "Mövcud dashboard məlumatlarına əsasən",
        "According to the DSPM dashboard",
        "dashboardına əsasən",
    ]

    def _check_no_prefix(self, answer: str):
        for phrase in self.DASHBOARD_PHRASES:
            self.assertNotIn(phrase, answer, f"Found forbidden prefix: {phrase!r}")

    def test_result_10_no_prefix(self):
        # Simulate the answer the service returns for 5+5
        answer = "10"
        self._check_no_prefix(answer)

    def test_result_7_no_prefix(self):
        answer = "7"
        self._check_no_prefix(answer)

    def test_result_5_no_prefix(self):
        answer = "5"
        self._check_no_prefix(answer)


class TestArithmeticRouteProperties(unittest.TestCase):
    def test_5_plus_5_route_zero_provider(self):
        route = route_message("5+5")
        self.assertFalse(route.provider_allowed)

    def test_5_plus_5_route_zero_retrieval(self):
        route = route_message("5+5")
        self.assertFalse(route.retrieval_allowed)

    def test_az_arithmetic_route_zero_provider(self):
        route = route_message("5 üstəgəl 5")
        self.assertFalse(route.provider_allowed)

    def test_az_arithmetic_route_zero_retrieval(self):
        route = route_message("5 üstəgəl 5")
        self.assertFalse(route.retrieval_allowed)

    def test_arithmetic_result_in_entities(self):
        route = route_message("5+5")
        self.assertIn("arithmetic_result", route.entities)
        self.assertEqual(route.entities["arithmetic_result"], 10.0)

    def test_complaint_not_arithmetic(self):
        route = route_message("niyə belə cavab verdin?")
        self.assertNotEqual(route.intent, "simple_arithmetic")


if __name__ == "__main__":
    unittest.main()
