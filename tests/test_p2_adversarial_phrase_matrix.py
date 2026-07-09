from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, setup_tenant


FORBIDDEN = (
    "Cavab dili qarışmışdı",
    "Cavabda dil qarışığı aşkarlandı",
    "sualı təkrar göndərin",
    "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm",
    "Say, siyahı və ya müqayisə sualını yazın",
    "Çok",
    "hazırım",
    "çekinmeyin",
    "Göstərilən 10 nəticə",
)


class P2AdversarialPhraseMatrixTests(unittest.TestCase):
    def test_phrase_matrix_high_risk_classes(self) -> None:
        scoped = ("haqqında məlumat ver", "biri haqqında", "birini aç", "hə onu ver", "ver də", "ver də bəs", "dedim axı")
        scan_ops = ("yeni skan et", "scan başlat", "mən manual etmiyim sən et", "file server scan edə bilmirsən?", "scan səhifəsindən edə bilmirsən?")
        meta = ("niyə söhbəti track etmirsən?", "niyə anlamırsan?", "nə əlaqə?", "mən bunu demədim")

        for phrase in scoped:
            with self.subTest(kind="scoped", phrase=phrase):
                principal, conv_id = setup_tenant(f"p2-scoped-{abs(hash(phrase))}")
                chat(principal, conv_id, "show 1 critical finding", language="az")
                chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
                response = chat(principal, conv_id, phrase, language="az")
                self.assertIn("MEDIUM", response.answer)
                self.assertNotIn("CRITICAL", response.answer)
                self.assertEqual(response.metadata.get("polish_gate_used"), True, response.metadata)

        for phrase in scan_ops:
            with self.subTest(kind="scan", phrase=phrase):
                principal, conv_id = setup_tenant(f"p2-scan-{abs(hash(phrase))}")
                response = chat(principal, conv_id, phrase, language="az")
                self.assertNotIn("CRITICAL - risk balı", response.answer)
                self.assertTrue("scan" in response.answer.lower())
                self.assertEqual(response.metadata.get("polish_operation_boundary_checked"), True, response.metadata)

        for phrase in meta:
            with self.subTest(kind="meta", phrase=phrase):
                principal, conv_id = setup_tenant(f"p2-meta-{abs(hash(phrase))}")
                chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
                response = chat(principal, conv_id, phrase, language="az")
                self.assertNotIn("Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm", response.answer)
                self.assertEqual(response.metadata.get("polish_gate_used"), True, response.metadata)

    def test_full_p0_p1_combined_golden_transcript(self) -> None:
        principal, conv_id = setup_tenant("p2-golden")
        scoped_turns = {
            "random biri haqqında məlumat ver",
            "biri haqqında dedim",
            "bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??",
            "ver də bəs",
        }
        turns = [
            "salam",
            "necəsən",
            "salam",
            "nələr edəbilirsən",
            "sistemdə neçə medium alert var?",
            "random biri haqqında məlumat ver",
            "biri haqqında dedim",
            "bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??",
            "ver də bəs",
            "yeni bir skan et",
            "File server scan səhifəsindən skan edəbilmirsən?",
            "niyə sən söhbəti track etmirsən?",
            "salam",
            "salam",
        ]

        for turn in turns:
            response = chat(principal, conv_id, turn, language="az")
            for forbidden in FORBIDDEN:
                self.assertNotIn(forbidden, response.answer, turn)
            if turn in scoped_turns:
                self.assertNotIn("ma_secret_boardpackets_000.docx", response.answer, turn)
                self.assertNotIn("CRITICAL", response.answer, turn)
            self.assertEqual(response.metadata.get("polish_gate_used"), True, response.metadata)
            self.assertEqual(latest_audit(principal).get("provider_call_count"), 0)


if __name__ == "__main__":
    unittest.main()
