"""P3 — polish gate blocks foreign script, mixed terms, and truncated prose."""
import unittest

from backend.copilot import conversation_polish as cp
from backend.copilot import fast_situation_arbiter as fsa


def _polish(answer: str, message: str = "nəələr edəbilirsən", **kw):
    return cp.validate_final_answer(
        message=message,
        answer=answer,
        language="az",
        metadata=kw.get("metadata", {"situation_id": "capability_question_typo"}),
        session_state={},
        task_type=kw.get("task_type", "capability_help"),
        intent=kw.get("intent", "capability_help"),
    )


class ScriptContaminationTests(unittest.TestCase):
    def test_arabic_script_blocked_and_replaced(self):
        decision = _polish("Həساس məlumatların ifşa olunması")
        self.assertFalse(fsa.contains_foreign_script(decision.answer), decision.answer)
        self.assertTrue(decision.metadata.get("script_contamination_blocked"))
        self.assertEqual(decision.metadata.get("script_contamination_ranges"), ["Arabic"])
        self.assertTrue(decision.answer.strip())

    def test_bare_arabic_word_blocked(self):
        decision = _polish("حساس məlumat sızıntısı")
        self.assertFalse(fsa.contains_foreign_script(decision.answer), decision.answer)
        self.assertTrue(decision.metadata.get("script_contamination_blocked"))


class TruncationRepairTests(unittest.TestCase):
    def test_truncated_capability_answer_repaired(self):
        answer = (
            "DSPM üzrə bunlarda kömək edə bilərəm:\n"
            "• tapıntıları saymaq\n"
            "• remediation planı vermək\n"
            "Əgər DSPM riskləri və tapıntıları ilə bağlı bir şey istəy"
        )
        decision = _polish(answer)
        self.assertTrue(decision.metadata.get("truncation_detected"))
        self.assertFalse(fsa.is_truncated(decision.answer), decision.answer)
        self.assertNotIn("istəy", decision.answer)


class MixedTermTests(unittest.TestCase):
    def test_forbidden_mixed_terms_removed(self):
        answer = (
            "Kömək edə bilərəm:\n"
            "* Scan summaryları\n"
            "* Kəritik tapıntılar\n"
            "* Remediasyon\n"
            "* Expose olunmuş sirlər\n"
            "* priotizasiya."
        )
        decision = _polish(answer)
        for term in cp.FORBIDDEN_MIXED_TERMS:
            self.assertNotIn(term, decision.answer)
        self.assertTrue(decision.answer.strip())


class EvidenceAnswerNotClobberedTests(unittest.TestCase):
    def test_evidence_answer_is_exempt(self):
        # A factual answer with a scan id should pass through untouched.
        answer = "CRITICAL tapıntı sayı: 3\nSkan: scan-2026-07-01  Metrik: file_level_finding_count"
        decision = cp.validate_final_answer(
            message="neçə kritik tapıntı var",
            answer=answer,
            language="az",
            metadata={"answer_type": "finding_count", "canonical_answer_used": True},
            session_state={},
            task_type="finding_count",
            intent="finding_count",
        )
        self.assertIn("scan-2026-07-01", decision.answer)
        self.assertFalse(decision.metadata.get("script_contamination_blocked"))


if __name__ == "__main__":
    unittest.main()
