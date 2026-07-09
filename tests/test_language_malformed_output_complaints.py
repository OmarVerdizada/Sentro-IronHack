from __future__ import annotations

import unittest

from backend.copilot.language_validator import ensure_final_response_language
from tests._repair_harness import chat, fresh


class MalformedOutputComplaintTests(unittest.TestCase):
    def test_oncuk_admits_malformed_word_no_english(self):
        p, conv = fresh("oncuk")
        r = chat(p, conv, "önçük nədir və ən sondaki tə nədir?")
        self.assertEqual(r.task_type, "malformed_output_complaint")
        self.assertIn("düzgün söz deyil", r.answer)
        self.assertIn("öncəki", r.answer)
        # No English sentence body.
        for marker in ("you can", "i apologize", "the following", "download"):
            self.assertNotIn(marker, r.answer.lower())

    def test_oncuk_should_exist_claim_still_explained(self):
        p, conv = fresh("oncuk2")
        r = chat(p, conv, "yox e mən sənə deyirəm ki önçük sözü azərbaycan dilində olmalıdı sən nə danışırsan?")
        self.assertEqual(r.task_type, "malformed_output_complaint")
        self.assertIn("düzgün söz deyil", r.answer)


class LanguageValidatorHardeningTests(unittest.TestCase):
    def test_strips_azerbaijanca_cavab_prefix(self):
        out = ensure_final_response_language("Azərbaycanca cavab:\nMEDIUM: 13", "az")
        self.assertFalse(out.lower().startswith("azərbaycanca cavab"))
        self.assertIn("MEDIUM: 13", out)

    def test_blocks_english_paragraph_under_az_lock(self):
        english = "You can download the report using the following link and then review the details."
        out = ensure_final_response_language(english, "az")
        self.assertNotIn("You can download", out)

    def test_repairs_fabricated_word_leak(self):
        out = ensure_final_response_language("Bu, öncük məlumatıdır.", "az")
        self.assertNotIn("öncük", out)
        self.assertIn("öncəki", out)

    def test_removes_stray_result_count_metadata(self):
        out = ensure_final_response_language("Haqlısınız, bu səhv idi. Göstərilən 10 nəticə.", "az")
        self.assertNotIn("Göstərilən 10 nəticə", out)
        self.assertIn("Haqlısınız", out)

    def test_stray_result_count_absent_from_complaint_route(self):
        p, conv = fresh("stray")
        chat(p, conv, "kritik tapıntıları göstər")
        r = chat(p, conv, "bu düz deyil, mən bunu istəmədim")
        self.assertNotIn("Göstərilən", r.answer)
        self.assertNotIn("nəticə.", r.answer)


if __name__ == "__main__":
    unittest.main()
