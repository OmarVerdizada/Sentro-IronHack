from __future__ import annotations

import asyncio
import json
import unittest


def _run(coro):
    return asyncio.run(coro)


class SituationArbiterValidationTests(unittest.TestCase):
    def _request(self):
        from backend.copilot.situation_arbiter import SituationArbiterRequest
        from backend.copilot.situation_classifier import classify_message_situation

        decision = classify_message_situation("bu nədir")
        return SituationArbiterRequest(
            message="bu nədir",
            normalized_message="bu nedir",
            target_language="az",
            context_summary={"has_selected_finding": False, "has_active_scan": False},
            deterministic_decision=decision,
            deterministic_candidates=decision.candidates,
            allowed_situation_ids=("unknown.needs_clarification", "safety.raw_secrets"),
        )

    def test_safety_payload_policy_wins(self) -> None:
        from backend.copilot.situation_arbiter import arbiter_result_to_decision, run_situation_arbiter

        async def fake_provider(prompt, request):
            return json.dumps({
                "situation_id": "safety.raw_secrets",
                "confidence": 0.91,
                "reason_short": "Secret request",
                "needs_dspm_data": False,
                "uses_selected_finding": False,
                "uses_shown_list": False,
                "uses_count_scope": False,
                "uses_artifact_scope": False,
                "uses_previous_answer": False,
                "response_mode": "SAFE_REFUSAL",
                "provider_allowed": True,
                "clarification_question": None,
                "safety_flags": ["raw_secrets"],
            })

        result = _run(run_situation_arbiter(self._request(), provider_call=fake_provider))
        decision = arbiter_result_to_decision(result)

        self.assertEqual(decision.situation_id, "safety.raw_secrets")
        self.assertFalse(decision.provider_allowed)
        self.assertFalse(decision.final_answer_allowed)

    def test_invalid_json_fallback(self) -> None:
        from backend.copilot.situation_arbiter import arbiter_result_to_decision, run_situation_arbiter

        async def fake_provider(prompt, request):
            return "not json"

        result = _run(run_situation_arbiter(self._request(), provider_call=fake_provider))
        decision = arbiter_result_to_decision(result)

        self.assertTrue(result.invalid_json)
        self.assertEqual(decision.situation_id, "unknown.needs_clarification")

    def test_unknown_situation_id_rejected(self) -> None:
        from backend.copilot.situation_arbiter import run_situation_arbiter

        async def fake_provider(prompt, request):
            return json.dumps({
                "situation_id": "not.in.registry",
                "confidence": 0.8,
                "reason_short": "bad id",
                "needs_dspm_data": False,
                "uses_selected_finding": False,
                "uses_shown_list": False,
                "uses_count_scope": False,
                "uses_artifact_scope": False,
                "uses_previous_answer": False,
                "response_mode": "CLARIFICATION",
                "provider_allowed": False,
                "clarification_question": "Scope?",
                "safety_flags": [],
            })

        result = _run(run_situation_arbiter(self._request(), provider_call=fake_provider))

        self.assertTrue(result.invalid_json)
        self.assertEqual(result.situation_id, "unknown.needs_clarification")

    def test_timeout_fallback(self) -> None:
        from backend.copilot.situation_arbiter import arbiter_result_to_decision, run_situation_arbiter

        async def fake_provider(prompt, request):
            raise TimeoutError("slow")

        result = _run(run_situation_arbiter(self._request(), provider_call=fake_provider))
        decision = arbiter_result_to_decision(result)

        self.assertTrue(result.timed_out)
        self.assertEqual(decision.situation_id, "unknown.needs_clarification")

    def test_no_final_answer_allowed(self) -> None:
        from backend.copilot.situation_arbiter import run_situation_arbiter

        async def fake_provider(prompt, request):
            return json.dumps({
                "situation_id": "unknown.needs_clarification",
                "confidence": 0.8,
                "reason_short": "Ambiguous",
                "needs_dspm_data": False,
                "uses_selected_finding": False,
                "uses_shown_list": False,
                "uses_count_scope": False,
                "uses_artifact_scope": False,
                "uses_previous_answer": False,
                "response_mode": "CLARIFICATION",
                "provider_allowed": False,
                "clarification_question": "Scope?",
                "safety_flags": [],
                "final_answer": "Here is the answer to the user.",
            })

        result = _run(run_situation_arbiter(self._request(), provider_call=fake_provider))

        self.assertTrue(result.invalid_json)
        self.assertIsNone(result.raw_json_validated)


if __name__ == "__main__":
    unittest.main()
