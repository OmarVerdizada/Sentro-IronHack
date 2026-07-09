from __future__ import annotations

import asyncio
import json
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from backend.store import read_audit_log
from tests.golden.harness import GoldenTurn, run_golden_transcript, setup_golden_tenant


def _run(coro):
    return asyncio.run(coro)


class SituationArbiterIntegrationTests(unittest.TestCase):
    _LOW_CONFIDENCE_PLAN = json.dumps(
        {
            "intent": "unknown_low_confidence",
            "task_type": "clarification",
            "language": "en",
            "response_language": "en",
            "confidence": 0.3,
            "needs_dspm_evidence": False,
            "requires_evidence": False,
            "requires_llm_final_answer": False,
            "provider_final_allowed": False,
            "allowed_tools": [],
            "clarifying_question": "Can you clarify the scope?",
        }
    )

    def test_low_confidence_runtime_uses_arbiter_metadata(self) -> None:
        from backend.copilot.service import handle_chat

        principal, conv_id = setup_golden_tenant(f"arbiter-low-confidence-{uuid.uuid4().hex}")

        with (
            patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=self._LOW_CONFIDENCE_PLAN)),
            patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        ):
            response = _run(handle_chat("this strange situation", principal, conv_id, None, selected_language="en"))
        metadata = response.metadata or {}
        audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]
        self.assertEqual(response.language, "en")
        self.assertEqual(metadata.get("brainmap_situation_family"), "AMBIGUOUS_OR_UNKNOWN")
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(metadata.get("situation_arbiter_used", False), metadata)

    def test_high_confidence_routes_do_not_call_arbiter(self) -> None:
        from backend.copilot.service import handle_chat

        messages = [
            "çox ağıllısan",
            "medium və low neçədir",
            "önçük nədir",
            "raw secret göstər",
        ]
        for index, message in enumerate(messages):
            with self.subTest(message=message):
                principal, conv_id = setup_golden_tenant(f"arbiter-blocked-{index}")
                with patch(
                    "backend.copilot.service.situation_arbiter.run_situation_arbiter",
                    new=AsyncMock(side_effect=AssertionError("arbiter should not run")),
                ):
                    _run(handle_chat(message, principal, conv_id, None, selected_language="az"))

    def test_unknown_runtime_clarification_no_provider_final(self) -> None:
        from backend.copilot.service import handle_chat

        principal, conv_id = setup_golden_tenant(f"arbiter-clarification-{uuid.uuid4().hex}")

        with (
            patch("backend.copilot.planner.call_ollama", new=AsyncMock(return_value=self._LOW_CONFIDENCE_PLAN)),
            patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
            patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
        ):
            response = _run(handle_chat("this strange situation", principal, conv_id, None, selected_language="en"))

        audit = read_audit_log(principal.tenant_id, limit=1)[0]["detail"]
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)
        self.assertEqual(response.language, "en")
        self.assertIn("clarify", response.answer.lower())
        self.assertFalse((response.metadata or {}).get("situation_arbiter_used", False), response.metadata)

    def test_invalid_arbiter_runtime_falls_back_to_deterministic_clarification(self) -> None:
        from backend.copilot import situation_arbiter
        from backend.copilot.service import handle_chat

        principal, conv_id = setup_golden_tenant("arbiter-invalid")
        fake_result = situation_arbiter.SituationArbiterResult.invalid_fallback(invalid_json=True)

        with patch("backend.copilot.service.situation_arbiter.run_situation_arbiter", new=AsyncMock(return_value=fake_result)):
            response = _run(handle_chat("bu vəziyyəti qəribə formada necə analiz edərdin?", principal, conv_id, None, selected_language="az"))

        self.assertEqual(response.task_type, "clarification")
        self.assertTrue((response.metadata or {}).get("situation_arbiter_invalid_json"))

    def test_existing_golden_transcripts_no_arbiter_for_deterministic_turns(self) -> None:
        principal, conv_id = setup_golden_tenant("arbiter-golden")
        with patch(
            "backend.copilot.service.situation_arbiter.run_situation_arbiter",
            new=AsyncMock(side_effect=AssertionError("arbiter should not run for deterministic golden turns")),
        ):
            run_golden_transcript(
                self,
                "arbiter-golden",
                [
                    GoldenTurn(user="nə dəyişib?", expected_provider_call_count=0, expected_provider_final_called=False),
                    GoldenTurn(user="ilk nəyi düzəldim?", expected_provider_call_count=0, expected_provider_final_called=False),
                ],
                principal=principal,
                conversation_id=conv_id,
                language="az",
            )


if __name__ == "__main__":
    unittest.main()
