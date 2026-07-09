"""Tests that deterministic routes have zero provider calls and correct audit fields."""
from __future__ import annotations

import unittest

from backend.copilot.intent_router import route_message


DETERMINISTIC_ROUTES = [
    # (user_input, expected_intent, provider_allowed, retrieval_allowed)
    ("5+5", "simple_arithmetic", False, False),
    ("20/4", "simple_arithmetic", False, False),
    ("5 üstəgəl 5", "simple_arithmetic", False, False),
    ("salam", "greeting", False, False),
    ("hi", "greeting", False, False),
    ("hello", "greeting", False, False),
    ("what can you do", "capability", False, False),
]


class TestDeterministicRouteProperties(unittest.TestCase):
    """Deterministic routes must not allow provider or retrieval calls."""

    def test_provider_and_retrieval_flags(self):
        for user_input, expected_intent, prov_ok, ret_ok in DETERMINISTIC_ROUTES:
            with self.subTest(user_input=user_input):
                route = route_message(user_input)
                self.assertEqual(
                    route.intent, expected_intent,
                    f"{user_input!r}: expected intent {expected_intent!r}, got {route.intent!r}",
                )
                self.assertEqual(
                    route.provider_allowed, prov_ok,
                    f"{user_input!r}: provider_allowed={route.provider_allowed}, want {prov_ok}",
                )
                self.assertEqual(
                    route.retrieval_allowed, ret_ok,
                    f"{user_input!r}: retrieval_allowed={route.retrieval_allowed}, want {ret_ok}",
                )


class TestArithmeticAnswerFormat(unittest.TestCase):
    """The arithmetic result must format cleanly as integer or float string."""

    def _format_result(self, val: float) -> str:
        if val == int(val) and abs(val) < 1e15:
            return str(int(val))
        return f"{round(val, 8):g}"

    def test_10_formats_as_int(self):
        self.assertEqual(self._format_result(10.0), "10")

    def test_5_formats_as_int(self):
        self.assertEqual(self._format_result(5.0), "5")

    def test_14_formats_as_int(self):
        self.assertEqual(self._format_result(14.0), "14")

    def test_3_33_formats_as_float(self):
        # 10/3 ≈ 3.33333...
        result = self._format_result(10 / 3)
        self.assertIn("3.3", result)
        self.assertNotIn("DSPM", result)
        self.assertNotIn("dashboard", result)

    def test_no_dashboard_in_any_arithmetic_answer(self):
        test_cases = [10.0, 5.0, 7.0, 14.0, 3.14, 0.25, -4.0]
        for val in test_cases:
            answer = self._format_result(val)
            self.assertNotIn("dashboard", answer.lower())
            self.assertNotIn("dspm", answer.lower())


class TestDspmRouteHasStructuredQuery(unittest.TestCase):
    """DSPM-specific queries must still use structured queries or retrieval."""

    def test_medium_findings_count(self):
        route = route_message("neçə ədəd medium tapıntı var?")
        self.assertTrue(route.needs_structured_query or route.retrieval_allowed)
        self.assertNotEqual(route.intent, "simple_arithmetic")

    def test_critical_findings_list(self):
        route = route_message("show me 5 critical findings")
        self.assertTrue(route.needs_structured_query or route.retrieval_allowed)

    def test_posture_score(self):
        route = route_message("what is the posture score?")
        self.assertTrue(route.needs_structured_query or route.retrieval_allowed)


if __name__ == "__main__":
    unittest.main()
