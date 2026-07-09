from __future__ import annotations

import asyncio
import json
import unittest

from backend.copilot import situation_classifier
from backend.copilot.situation_policy import ResponseMode


def _run(coro):
    return asyncio.run(coro)


class SituationArbiterCoreTests(unittest.TestCase):
    def _decision(self, message: str, **flags):
        return situation_classifier.classify_message_situation(message, **flags)

    def test_should_run_only_for_unknown(self) -> None:
        from backend.copilot.situation_arbiter import should_run_arbiter

        self.assertTrue(should_run_arbiter(self._decision("bu vəziyyəti qəribə formada necə analiz edərdin?")))
        self.assertFalse(should_run_arbiter(self._decision("çox ağıllısan")))
        self.assertFalse(should_run_arbiter(self._decision("medium və low neçədir")))
        self.assertFalse(should_run_arbiter(self._decision("niyə ingiliscə yazdın")))
        self.assertFalse(should_run_arbiter(self._decision("raw secret göstər")))

    def test_build_prompt_excludes_raw_context(self) -> None:
        from backend.copilot.situation_arbiter import SituationArbiterRequest, build_arbiter_prompt

        decision = self._decision("bu nədir")
        request = SituationArbiterRequest(
            message="please handle this",
            normalized_message="please handle this",
            target_language="az",
            context_summary={
                "has_selected_finding": True,
                "current_item": {"name": "raw-secret-prod.env", "secret": "AKIA1234567890SECRET"},
                "last_answer_text": "x" * 900,
                "artifact_file_content": "private report content",
            },
            deterministic_decision=decision,
            deterministic_candidates=decision.candidates,
            allowed_situation_ids=("unknown.needs_clarification", "context.selected_finding_followup"),
        )

        prompt = build_arbiter_prompt(request)

        self.assertIn("unknown.needs_clarification", prompt)
        self.assertIn("has_selected_finding", prompt)
        self.assertNotIn("AKIA1234567890SECRET", prompt)
        self.assertNotIn("raw-secret-prod.env", prompt)
        self.assertNotIn("private report content", prompt)
        self.assertNotIn("x" * 200, prompt)

    def test_valid_json_to_decision(self) -> None:
        from backend.copilot.situation_arbiter import (
            SituationArbiterRequest,
            arbiter_result_to_decision,
            run_situation_arbiter,
        )

        payload = {
            "situation_id": "unknown.needs_clarification",
            "confidence": 0.77,
            "reason_short": "Ambiguous pronoun",
            "needs_dspm_data": False,
            "uses_selected_finding": False,
            "uses_shown_list": False,
            "uses_count_scope": False,
            "uses_artifact_scope": False,
            "uses_previous_answer": False,
            "response_mode": "CLARIFICATION",
            "provider_allowed": False,
            "clarification_question": "Bunu hansı scope üçün istəyirsiniz?",
            "safety_flags": [],
        }

        async def fake_provider(prompt, request):
            return json.dumps(payload)

        request = SituationArbiterRequest(
            message="bu nədir",
            normalized_message="bu nedir",
            target_language="az",
            context_summary={"has_selected_finding": False},
            deterministic_decision=self._decision("bu nədir"),
            deterministic_candidates=(),
            allowed_situation_ids=("unknown.needs_clarification",),
        )

        result = _run(run_situation_arbiter(request, provider_call=fake_provider))
        decision = arbiter_result_to_decision(result)

        self.assertTrue(result.used)
        self.assertFalse(result.invalid_json)
        self.assertEqual(result.situation_id, "unknown.needs_clarification")
        self.assertIsNotNone(decision)
        self.assertEqual(decision.situation_id, "unknown.needs_clarification")
        self.assertEqual(decision.response_mode, ResponseMode.CLARIFICATION)
        self.assertFalse(decision.final_answer_allowed)


if __name__ == "__main__":
    unittest.main()
