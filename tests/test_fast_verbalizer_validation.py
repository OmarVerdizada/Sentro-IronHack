from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch

from backend.copilot.situation_policy import SituationCandidate, build_decision_from_candidate


def _run(coro):
    return asyncio.run(coro)


def _decision(situation_id: str):
    return build_decision_from_candidate(
        SituationCandidate(
            situation_id=situation_id,
            confidence=0.95,
            priority=40,
            matched=True,
            reason="test decision",
            signals=("test",),
        )
    )


def _request(**overrides):
    from backend.copilot.verbalizer import VerbalizerRequest

    data = {
        "safe_draft": "Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
        "situation_decision": _decision("social.praise"),
        "target_language": "az",
        "style_hint": "short",
        "max_words": 20,
        "max_tokens": 60,
        "metadata": {"conversation_id": "validation-conv"},
    }
    data.update(overrides)
    return VerbalizerRequest(**data)


class FastVerbalizerValidationTests(unittest.TestCase):
    def test_invalid_language_uses_fallback(self) -> None:
        from backend.copilot.verbalizer import run_fast_verbalizer

        async def fake_provider(prompt, request):
            return "Thanks. I am ready to help with DSPM risks."

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(_request(), provider_call=fake_provider))

        self.assertTrue(result.validation_failed)
        self.assertTrue(result.fallback_used)
        self.assertNotEqual(result.text, "Thanks. I am ready to help with DSPM risks.")

    def test_added_fact_rejected(self) -> None:
        from backend.copilot.verbalizer import run_fast_verbalizer

        async def fake_provider(prompt, request):
            return "Report hazırdır, scan yoxladım."

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(_request(), provider_call=fake_provider))

        self.assertTrue(result.validation_failed)
        self.assertTrue(result.fallback_used)
        self.assertNotIn("Report hazırdır", result.text)

    def test_forbidden_prefix_rejected(self) -> None:
        from backend.copilot.verbalizer import run_fast_verbalizer

        async def fake_provider(prompt, request):
            return "Azərbaycanca cavab: Çox sağ ol."

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(_request(), provider_call=fake_provider))

        self.assertTrue(result.validation_failed)
        self.assertTrue(result.fallback_used)
        self.assertNotIn("Azərbaycanca cavab:", result.text)

    def test_length_limit(self) -> None:
        from backend.copilot.verbalizer import run_fast_verbalizer

        async def fake_provider(prompt, request):
            return " ".join(["çox"] * 60)

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(_request(max_words=10), provider_call=fake_provider))

        self.assertTrue(result.validation_failed)
        self.assertTrue(result.fallback_used)

    def test_numbers_or_filenames_not_in_safe_draft_are_rejected(self) -> None:
        from backend.copilot.verbalizer import validate_verbalizer_output

        ok, errors = validate_verbalizer_output("Çox sağ ol. 42 risk prod.env faylında qaldı.", _request())

        self.assertFalse(ok)
        self.assertTrue(any("unsupported_fact" in error or "new_number" in error for error in errors))

    def test_clarification_fallback_uses_safe_draft(self) -> None:
        from backend.copilot.verbalizer import fallback_verbalization

        request = _request(
            safe_draft="Hansı scope-u nəzərdə tutursunuz?",
            situation_decision=_decision("unknown.needs_clarification"),
            max_words=12,
        )

        self.assertEqual(fallback_verbalization(request), "Hansı scope-u nəzərdə tutursunuz?")


if __name__ == "__main__":
    unittest.main()
