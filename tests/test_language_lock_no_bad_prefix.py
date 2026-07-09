from __future__ import annotations

import unittest


FORBIDDEN_VISIBLE_STRINGS = (
    "Azərbaycan dilinə uyğunlaşdırılmış cavab:",
    "The local AI model is temporarily unavailable",
    "The query cannot be answered in Azerbaijani",
    "Cavabı Azərbaycan dilinə tam keyfiyyətli çevirmək mümkün olmadı",
)


class LanguageLockNoBadPrefixTests(unittest.TestCase):
    def test_translation_fallback_does_not_prefix_or_echo_english_failure(self):
        from backend.copilot.translator import _safe_az_translation_fallback

        answer = _safe_az_translation_fallback("The local AI model is temporarily unavailable. Please try again after Ollama is running.")
        for forbidden in FORBIDDEN_VISIBLE_STRINGS:
            self.assertNotIn(forbidden, answer)
        self.assertIn("Model", answer)
        self.assertIn("struktur", answer.lower())

    def test_guardrails_mark_bad_prefix_answer_as_bad(self):
        from backend.copilot.guardrails import is_bad_visible_answer

        self.assertTrue(is_bad_visible_answer("Azərbaycan dilinə uyğunlaşdırılmış cavab:\nHello", "az"))


if __name__ == "__main__":
    unittest.main()
