from __future__ import annotations

import unittest

from backend.copilot import language_service, situation_classifier
from tests._canonical_answer_harness import chat, latest_audit, setup_tenant
from tests.golden.harness import GoldenTurn, run_golden_transcript


FORBIDDEN = (
    "Cavabda dil qarışığı aşkarlandı",
    "sualı təkrar göndərin",
    "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm",
    "Çok",
    "çekinmeyin",
    "hazırım",
    "Göstərilən 10 nəticə",
)


class P0SituationIntelligenceGuardrailsTests(unittest.TestCase):
    def test_capability_typo_routes_without_turkish_or_provider(self) -> None:
        decision = situation_classifier.classify_message_situation("nağarabilirsən")
        self.assertIsNotNone(decision)
        self.assertEqual(decision.situation_id, "capability.what_can_you_do")

        principal, conv_id = setup_tenant("p0-capability-typo")
        response = chat(principal, conv_id, "nağarabilirsən", language="az")
        audit = latest_audit(principal)

        self.assertIn("DSPM", response.answer)
        self.assertNotIn("Çok", response.answer)
        self.assertNotIn("çekinmeyin", response.answer)
        self.assertNotIn("hazırım", response.answer)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)
        self.assertEqual(audit.get("p0_guardrail_used"), True, audit)
        self.assertIn(audit.get("situation_id"), {"capability.what_can_you_do", "capability_question_typo"})

    def test_language_validator_internal_fallback_is_hidden(self) -> None:
        answer = language_service.enforce_language("Çok iyidir, hazırım, çekinmeyin.", "az")

        self.assertNotIn("Cavabda dil qarışığı aşkarlandı", answer)
        self.assertNotIn("sualı təkrar göndərin", answer)
        self.assertNotIn("Çok", answer)
        self.assertNotIn("çekinmeyin", answer)
        self.assertNotIn("hazırım", answer)
        self.assertIn("yaxşıdır", answer)

    def test_repeated_greetings_vary_without_provider(self) -> None:
        principal, conv_id = setup_tenant("p0-repeated-greeting")
        answers: list[str] = []
        audits: list[dict] = []

        for _ in range(4):
            response = chat(principal, conv_id, "salam", language="az")
            answers.append(response.answer)
            audits.append(latest_audit(principal))

        self.assertGreater(len(set(answers)), 1, answers)
        for index, audit in enumerate(audits, start=1):
            self.assertEqual(audit.get("provider_call_count"), 0, audit)
            self.assertEqual(audit.get("social_repetition_count"), index, audit)
            self.assertIsNotNone(audit.get("response_variant_id"), audit)

    def test_alert_count_clarifies_finding_metric(self) -> None:
        principal, conv_id = setup_tenant("p0-alert-count")
        response = chat(principal, conv_id, "sistemdə neçə ədəd alert var", language="az")
        audit = latest_audit(principal)

        self.assertIn("alert", response.answer.lower())
        self.assertIn("tapıntı", response.answer.lower())
        self.assertEqual(audit.get("metric_name"), "file_level_finding_count", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_full_failing_transcript_has_no_forbidden_outputs(self) -> None:
        turns = [
            "salam",
            "nətərsən",
            "nağarabilirsən",
            "deyirəm ki nə edəbilirsən?",
            "sistemdə neçə ədəd alert var",
            "yeni bir skan verə",
            "yeni bir skan et",
            "Fiel server scan səhifəsindən skan edəbilmirsən?",
            "yox e mən sənə deyirəm sən yeni skan et mən manual etmiyim",
            "45884+56",
            "neçə ədəd low tapıntı var",
            "haqqında məlumat ver",
            "low tapıntı haqqında məlumat verməliydin e sən bu nədi verdin",
            "niyə sən söhbəti track etmirsən?",
            "salam",
            "salam",
            "salam",
            "salam",
        ]

        run_golden_transcript(
            self,
            "p0-real-failing-flow",
            [
                GoldenTurn(
                    turn,
                    forbidden_contains=list(FORBIDDEN),
                    expected_provider_call_count=0,
                    expected_provider_final_called=False,
                    expected_provider_planning_called=False,
                    expected_translator_called=False,
                )
                for turn in turns
            ],
        )


if __name__ == "__main__":
    unittest.main()
