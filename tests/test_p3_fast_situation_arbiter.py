"""P3 — unit tests for the fast situation arbiter (zero-provider mechanism)."""
import unittest

from backend.copilot import fast_situation_arbiter as fsa
from backend.copilot import situation_guardrails


CAPABILITY_MATRIX = [
    "nələr edəbilirsən",
    "nə edəbilirsən",
    "nəələr edəbilirsən",
    "nəəələr edə bilərsən",
    "nə edə bilirsən",
    "nə edə bilərsən",
    "nəynən kömək edə bilərsən",
    "nə bacarırsan",
    "nə bacararsan",
    "nağarabilirsən",
    "neyniyə bilirsən",
    "neler ede bilersen",
    "deyirəm ki nə edəbilirsən",
    "nəynən kömək edirsən",
    "nə iş görürsən",
    "sən nə edə bilərsən",
]

NOT_CAPABILITY = [
    "sistemdə neçə medium alert var?",
    "random biri haqqında məlumat ver",
    "biri haqqında dedim",
    "nə qədər kritik tapıntı var",
    "ən riskli faylı göstər",
]


class FastArbiterCapabilityTests(unittest.TestCase):
    def test_capability_matrix_matches(self):
        for message in CAPABILITY_MATRIX:
            with self.subTest(message=message):
                self.assertTrue(fsa.is_capability_question(message), message)
                # Guardrails must agree so the existing zero-provider route fires.
                self.assertTrue(situation_guardrails.is_capability_typo_question(message), message)
                decision = fsa.classify_fast_situation(message)
                self.assertIsNotNone(decision)
                self.assertEqual(decision.situation_id, "capability_question_typo")
                self.assertFalse(decision.provider_allowed)
                self.assertFalse(decision.planner_allowed)
                self.assertFalse(decision.translator_allowed)
                self.assertFalse(decision.uses_dspm_data)

    def test_non_capability_not_hijacked(self):
        for message in NOT_CAPABILITY:
            with self.subTest(message=message):
                self.assertFalse(fsa.is_capability_question(message), message)
                self.assertFalse(situation_guardrails.is_capability_typo_question(message), message)


class FastArbiterSituationTests(unittest.TestCase):
    def test_greeting_status_thanks_praise(self):
        cases = {
            "salam": "greeting",
            "necəsən": "status_check",
            "sağ ol": "thanks",
            "çox sağ ol": "thanks",
            "super": "praise",
            "əlasan": "praise",
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                decision = fsa.classify_fast_situation(message)
                self.assertIsNotNone(decision, message)
                self.assertEqual(decision.situation_id, expected, message)
                self.assertFalse(decision.provider_allowed, message)

    def test_short_lightweight_input_blocks_provider(self):
        decision = fsa.classify_fast_situation("nə əlaqə")
        self.assertIsNotNone(decision)
        self.assertFalse(decision.provider_allowed)
        self.assertTrue(decision.metadata.get("lightweight_input_provider_blocked"))

    def test_metadata_is_safe(self):
        decision = fsa.classify_fast_situation("nəələr edəbilirsən")
        meta = decision.to_metadata()
        self.assertTrue(meta["fast_situation_arbiter_used"])
        self.assertTrue(meta["provider_suppressed_for_fast_situation"])
        self.assertEqual(meta["fast_situation_id"], "capability_question_typo")


class ForeignScriptGuardTests(unittest.TestCase):
    def test_detects_and_strips_arabic(self):
        text = "Həساس məlumatların ifşa olunması"
        self.assertTrue(fsa.contains_foreign_script(text))
        self.assertEqual(fsa.foreign_script_ranges(text), ["Arabic"])
        repaired = fsa.repair_foreign_script(text)
        self.assertFalse(fsa.contains_foreign_script(repaired))

    def test_clean_text_has_no_script(self):
        self.assertFalse(fsa.contains_foreign_script("Dəstəklənir: scan xülasələri"))


class TruncationGuardTests(unittest.TestCase):
    def test_dangling_and_stem_truncation(self):
        for bad in [
            "Əgər DSPM riskləri və tapıntıları ilə bağlı bir şey istəy",
            "kömək edə",
            "məlumat verə",
            "sualınız varsa",
        ]:
            with self.subTest(bad=bad):
                self.assertTrue(fsa.is_truncated(bad), bad)

    def test_complete_text_not_flagged(self):
        self.assertFalse(fsa.is_truncated("DSPM riskləri ilə kömək edə bilərəm."))
        self.assertFalse(fsa.is_truncated("• tapıntıları saymaq"))

    def test_repair_keeps_bullets_drops_fragment(self):
        text = "Bunlarda kömək edə bilərəm:\n• saymaq\n• filtrləmək\nƏgər bir şey istəy"
        repaired = fsa.repair_truncation(text)
        self.assertFalse(fsa.is_truncated(repaired))
        self.assertIn("filtrləmək", repaired)
        self.assertNotIn("istəy", repaired)


if __name__ == "__main__":
    unittest.main()
