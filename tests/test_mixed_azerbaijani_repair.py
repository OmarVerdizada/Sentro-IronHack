from __future__ import annotations

import unittest

from tests.test_language_package_consolidation import _assert_zero_provider, _chat, _fresh

from backend.copilot import language_service


class MixedAzerbaijaniRepairTests(unittest.TestCase):
    def test_mixed_english_paragraph_is_blocked_or_repaired(self):
        text = "I apologize for the inconvenience. You can download the report here."
        validation = language_service.validate_mixed_language(text, "az")
        self.assertFalse(validation.ok)
        enforced = language_service.enforce_language(text, "az")
        self.assertNotIn("I apologize", enforced)
        self.assertNotIn("You can download", enforced)
        self.assertIn("Azərbaycan", enforced)

    def test_mixed_security_phrase_is_flagged(self):
        text = "If leaked, it can enable unauthorized giriş, token misuse, or credential reuse."
        validation = language_service.validate_mixed_language(text, "az")
        self.assertFalse(validation.ok)
        self.assertIn("mixed_language:unauthorized_giris", validation.violations)

    def test_malformed_output_complaint_is_azerbaijani_and_no_selected_context(self):
        principal, conv_id = _fresh("malformed")
        _chat(principal, conv_id, "show 1 critical finding", "az")

        response = _chat(principal, conv_id, "önçük nədir və ən sondakı tə nədir?", "az")

        self.assertEqual(response.task_type, "malformed_output_complaint")
        self.assertIn("Önçük Azərbaycan dilində düzgün söz deyil", response.answer)
        self.assertIn("Sondakı tə isə yarımçıq qalmış cavab hissəsidir", response.answer)
        self.assertNotIn("Selected finding", response.answer)
        self.assertNotIn("Seçilmiş tapıntı", response.answer)
        self.assertNotIn("You can", response.answer)
        _assert_zero_provider(self, principal)

    def test_language_complaint_is_azerbaijani_no_retrieval_or_selected_context(self):
        principal, conv_id = _fresh("language-complaint")
        _chat(principal, conv_id, "show 1 critical finding", "az")

        response = _chat(principal, conv_id, "niyə həm azərbaycan həm ingilis dilində cavab verdin?", "az")

        self.assertEqual(response.task_type, "language_complaint")
        self.assertIn("Haqlısınız", response.answer)
        self.assertIn("Azərbaycan dilində", response.answer)
        self.assertNotIn("Seçilmiş tapıntı", response.answer)
        self.assertEqual(response.sources, [])
        self.assertEqual(response.tools_used, [])
        _assert_zero_provider(self, principal)

    def test_no_forbidden_active_route_text_survives_polish(self):
        bad = (
            "Azərbaycanca cavab:\n"
            "reviewyın reviewndı unauthorized giriş restrict giriş. "
            "Göstərilən 10 nəticə. tapinti melumat secilmis istifade eded gore"
        )
        repaired = language_service.enforce_language(bad, "az")
        for forbidden in (
            "Azərbaycanca cavab:",
            "reviewyın",
            "reviewndı",
            "unauthorized giriş",
            "restrict giriş",
            "Göstərilən 10 nəticə",
            "tapinti",
            "melumat",
            "secilmis",
            "istifade",
            "eded",
            "gore",
        ):
            self.assertNotIn(forbidden, repaired)


if __name__ == "__main__":
    unittest.main()
