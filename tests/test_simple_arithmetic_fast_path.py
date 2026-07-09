"""Tests for the simple_arithmetic fast-path intent (no provider, no retrieval, no dashboard prefix)."""
from __future__ import annotations

import unittest

from backend.copilot.intent_router import route_message, _detect_arithmetic, _safe_eval_arith


class TestSafeEvalArith(unittest.TestCase):
    def test_addition(self):
        self.assertEqual(_safe_eval_arith("5+5"), 10.0)

    def test_subtraction(self):
        self.assertEqual(_safe_eval_arith("10-3"), 7.0)

    def test_multiplication(self):
        self.assertEqual(_safe_eval_arith("2*7"), 14.0)

    def test_division(self):
        self.assertEqual(_safe_eval_arith("20/4"), 5.0)

    def test_division_by_zero(self):
        self.assertIsNone(_safe_eval_arith("5/0"))

    def test_chained(self):
        self.assertEqual(_safe_eval_arith("2+3*4"), 14.0)

    def test_non_arithmetic(self):
        self.assertIsNone(_safe_eval_arith("hello"))

    def test_overflow_rejected(self):
        self.assertIsNone(_safe_eval_arith("999**999"))

    def test_no_shell_exec(self):
        # Must not execute arbitrary code
        self.assertIsNone(_safe_eval_arith("__import__('os').system('echo bad')"))


class TestDetectArithmetic(unittest.TestCase):
    def test_simple_addition(self):
        result = _detect_arithmetic("5+5")
        self.assertEqual(result, 10.0)

    def test_with_spaces(self):
        result = _detect_arithmetic("5 + 5")
        self.assertEqual(result, 10.0)

    def test_subtraction(self):
        result = _detect_arithmetic("10 - 3")
        self.assertEqual(result, 7.0)

    def test_multiplication(self):
        result = _detect_arithmetic("2 * 7")
        self.assertEqual(result, 14.0)

    def test_division(self):
        result = _detect_arithmetic("20 / 4")
        self.assertEqual(result, 5.0)

    def test_az_usteqel(self):
        # Normalized "5 üstəgəl 5" becomes "5 usteqel 5"
        result = _detect_arithmetic("5 usteqel 5")
        self.assertEqual(result, 10.0)

    def test_english_plus(self):
        result = _detect_arithmetic("5 plus 5")
        self.assertEqual(result, 10.0)

    def test_english_minus(self):
        result = _detect_arithmetic("10 minus 3")
        self.assertEqual(result, 7.0)

    def test_english_times(self):
        result = _detect_arithmetic("3 times 4")
        self.assertEqual(result, 12.0)

    def test_divided_by(self):
        result = _detect_arithmetic("20 divided by 4")
        self.assertEqual(result, 5.0)

    def test_non_arithmetic(self):
        self.assertIsNone(_detect_arithmetic("hello world"))

    def test_plain_number_not_arithmetic(self):
        self.assertIsNone(_detect_arithmetic("10"))

    def test_dspm_query_not_arithmetic(self):
        self.assertIsNone(_detect_arithmetic("how many critical findings"))


class TestRouteMessageArithmetic(unittest.TestCase):
    def _route(self, msg):
        return route_message(msg)

    def test_5_plus_5_intent(self):
        route = self._route("5+5")
        self.assertEqual(route.intent, "simple_arithmetic")

    def test_5_plus_5_result(self):
        route = self._route("5+5")
        self.assertEqual(route.entities.get("arithmetic_result"), 10.0)

    def test_no_retrieval_allowed(self):
        route = self._route("5+5")
        self.assertFalse(route.retrieval_allowed)

    def test_no_provider_allowed(self):
        route = self._route("5+5")
        self.assertFalse(route.provider_allowed)

    def test_az_usteqel(self):
        route = self._route("5 üstəgəl 5")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertEqual(route.entities.get("arithmetic_result"), 10.0)

    def test_division(self):
        route = self._route("20/4")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertEqual(route.entities.get("arithmetic_result"), 5.0)

    def test_subtraction(self):
        route = self._route("10 - 3")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertEqual(route.entities.get("arithmetic_result"), 7.0)

    def test_multiplication(self):
        route = self._route("2*7")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertEqual(route.entities.get("arithmetic_result"), 14.0)

    def test_english_plus(self):
        route = self._route("5 plus 5")
        self.assertEqual(route.intent, "simple_arithmetic")
        self.assertEqual(route.entities.get("arithmetic_result"), 10.0)

    def test_reason_is_fast_path(self):
        route = self._route("5+5")
        self.assertEqual(route.reason, "arithmetic_fast_path")

    def test_greeting_not_arithmetic(self):
        route = self._route("salam")
        self.assertNotEqual(route.intent, "simple_arithmetic")

    def test_dspm_query_not_arithmetic(self):
        route = self._route("neçə ədəd critical tapıntı var?")
        self.assertNotEqual(route.intent, "simple_arithmetic")

    def test_plain_number_not_arithmetic(self):
        # A bare number is ambiguous — should not be classified as arithmetic
        route = self._route("10")
        self.assertNotEqual(route.intent, "simple_arithmetic")


if __name__ == "__main__":
    unittest.main()
