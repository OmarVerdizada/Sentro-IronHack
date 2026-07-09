from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, setup_tenant


FORBIDDEN = (
    "Cavab dili qarışmışdı",
    "Cavabda dil qarışığı aşkarlandı",
    "sualı təkrar göndərin",
    "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm",
    "Say, siyahı və ya müqayisə sualını yazın",
)


class P1CorrectionAnswerObligationTests(unittest.TestCase):
    def test_explicit_correction_recovers_medium_detail(self) -> None:
        principal, conv_id = setup_tenant("p1-correction")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        chat(principal, conv_id, "random biri haqqında məlumat ver", language="az")
        response = chat(principal, conv_id, "bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??", language="az")
        audit = latest_audit(principal)

        self.assertIn("Haqlısınız", response.answer)
        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        self.assertEqual(audit.get("task_frame_action"), "representative_detail", audit)
        self.assertEqual(audit.get("recovery_controller_used"), True, audit)
        self.assertEqual(audit.get("pending_frame_fulfilled"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_ver_de_bes_continues_correction_frame(self) -> None:
        principal, conv_id = setup_tenant("p1-ver-de-bes")

        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        chat(principal, conv_id, "bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??", language="az")
        response = chat(principal, conv_id, "ver də bəs", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        for forbidden in FORBIDDEN:
            self.assertNotIn(forbidden, response.answer)
        self.assertEqual(audit.get("answer_obligation_used"), True, audit)
        self.assertEqual(audit.get("pending_frame_fulfilled"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_golden_failing_transcript_after_p0(self) -> None:
        principal, conv_id = setup_tenant("p1-golden")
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
        ]

        scoped_answers: list[str] = []
        for turn in turns:
            response = chat(principal, conv_id, turn, language="az")
            if turn not in turns[:5]:
                scoped_answers.append(response.answer)

        for answer in scoped_answers:
            self.assertIn("MEDIUM", answer)
            self.assertNotIn("CRITICAL", answer)
            self.assertNotIn("ma_secret_boardpackets_000.docx", answer)
            for forbidden in FORBIDDEN:
                self.assertNotIn(forbidden, answer)


if __name__ == "__main__":
    unittest.main()
