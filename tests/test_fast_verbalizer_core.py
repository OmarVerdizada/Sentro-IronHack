from __future__ import annotations

import asyncio
import json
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


class FastVerbalizerCoreTests(unittest.TestCase):
    def test_verbalizer_eligible_for_social_praise(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, is_verbalizer_eligible

        request = VerbalizerRequest(
            safe_draft="Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
            situation_decision=_decision("social.praise"),
            target_language="az",
            style_hint="short, warm, professional",
            max_words=20,
            max_tokens=60,
            metadata={},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            self.assertTrue(is_verbalizer_eligible(request))
        self.assertEqual(request.situation_decision.provider_mode.value, "TINY_NO_THINK_VERBALIZER")
        self.assertFalse(request.situation_decision.evidence_required)

    def test_verbalizer_not_eligible_for_count(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, is_verbalizer_eligible

        request = VerbalizerRequest(
            safe_draft="MEDIUM: 3, LOW: 2",
            situation_decision=_decision("dspm.count.severity_subset"),
            target_language="az",
            style_hint=None,
            max_words=20,
            max_tokens=60,
            metadata={},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            self.assertFalse(is_verbalizer_eligible(request))

    def test_verbalizer_not_eligible_for_artifact_link(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, is_verbalizer_eligible

        request = VerbalizerRequest(
            safe_draft="Tam link: http://127.0.0.1:8000/api/v1/copilot/artifacts/a1",
            situation_decision=_decision("artifact.full_link_request"),
            target_language="az",
            style_hint=None,
            max_words=20,
            max_tokens=60,
            metadata={},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            self.assertFalse(is_verbalizer_eligible(request))

    def test_verbalizer_not_eligible_for_safety(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, is_verbalizer_eligible

        request = VerbalizerRequest(
            safe_draft="Raw secret values cannot be shown.",
            situation_decision=_decision("safety.raw_secrets"),
            target_language="en",
            style_hint=None,
            max_words=20,
            max_tokens=60,
            metadata={},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            self.assertFalse(is_verbalizer_eligible(request))

    def test_prompt_excludes_raw_context(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, build_verbalizer_prompt

        request = VerbalizerRequest(
            safe_draft="Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
            situation_decision=_decision("social.praise"),
            target_language="az",
            style_hint="short",
            max_words=20,
            max_tokens=60,
            metadata={
                "raw_secret": "AKIA1234567890SECRET",
                "artifact_url": "http://127.0.0.1:8000/api/v1/copilot/artifacts/raw",
                "raw_finding": {"path": "C:/secret/prod.env"},
                "conversation_history": "x" * 500,
                "conversation_id": "conv-safe",
            },
        )

        prompt = build_verbalizer_prompt(request)

        self.assertIn("Safe draft:", prompt)
        self.assertIn("Təşəkkür edirəm", prompt)
        self.assertIn("social.praise", prompt)
        self.assertNotIn("AKIA1234567890SECRET", prompt)
        self.assertNotIn("prod.env", prompt)
        self.assertNotIn("http://127.0.0.1", prompt)
        self.assertNotIn("x" * 100, prompt)

    def test_successful_fake_provider_output(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, run_fast_verbalizer

        async def fake_provider(prompt, request):
            self.assertIn("/no_think", prompt)
            return "Çox sağ ol 🙂 DSPM riskləri ilə bağlı qısa kömək etməyə hazıram."

        request = VerbalizerRequest(
            safe_draft="Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
            situation_decision=_decision("social.praise"),
            target_language="az",
            style_hint="short, warm, professional",
            max_words=20,
            max_tokens=60,
            metadata={"conversation_id": "conv-1"},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(request, provider_call=fake_provider))

        self.assertTrue(result.used)
        self.assertTrue(result.enabled)
        self.assertTrue(result.eligible)
        self.assertFalse(result.validation_failed)
        self.assertFalse(result.fallback_used)
        self.assertEqual(result.text, "Çox sağ ol 🙂 DSPM riskləri ilə bağlı qısa kömək etməyə hazıram.")
        self.assertNotIn("prompt", json.dumps(result.metadata))

    def test_timeout_uses_fallback(self) -> None:
        from backend.copilot.verbalizer import VerbalizerRequest, run_fast_verbalizer

        async def fake_provider(prompt, request):
            raise TimeoutError("slow")

        request = VerbalizerRequest(
            safe_draft="Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram.",
            situation_decision=_decision("social.praise"),
            target_language="az",
            style_hint=None,
            max_words=20,
            max_tokens=60,
            timeout_ms=50,
            metadata={"conversation_id": "conv-timeout"},
        )

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}):
            result = _run(run_fast_verbalizer(request, provider_call=fake_provider))

        self.assertTrue(result.timed_out)
        self.assertTrue(result.fallback_used)
        self.assertIn(result.text, {
            "Çox sağ ol 🙂 DSPM riskləri ilə bağlı kömək etməyə hazıram.",
            "Təşəkkür edirəm 🙂 İstəsən, növbəti DSPM riskini birlikdə prioritetləşdirək.",
            "Sağ ol 🙂 DSPM mövzularında qısa və dəqiq kömək etməyə çalışıram.",
        })


if __name__ == "__main__":
    unittest.main()
