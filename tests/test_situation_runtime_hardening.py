from __future__ import annotations

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot import situation_policy
from backend.copilot.schemas import ChatResponse
from backend.copilot.service import handle_chat
from backend.copilot.verbalizer import VerbalizerRequest, run_fast_verbalizer
from backend.store import read_audit_log
from tests.golden.harness import setup_golden_tenant


def _run(coro):
    return asyncio.run(coro)


def _words(text: str) -> int:
    return len(str(text or "").split())


def _audit(principal) -> dict:
    rows = read_audit_log(principal.tenant_id, limit=1)
    return rows[0]["detail"] if rows else {}


async def _fail_provider(*args, **kwargs):
    raise AssertionError("unexpected provider call")


class SituationRuntimeHardeningTests(unittest.TestCase):
    def _chat(self, principal, conv_id: str, message: str, *, language: str = "az") -> ChatResponse:
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), patch(
            "backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))
        ), patch(
            "backend.copilot.language_understanding.call_ollama",
            new=AsyncMock(side_effect=AssertionError("language provider called")),
        ):
            return _run(handle_chat(message, principal, conv_id, None, selected_language=language))

    def assert_zero_provider_roles(self, metadata: dict, audit: dict) -> None:
        merged = dict(metadata or {})
        merged.update(audit or {})
        for key in (
            "verbalizer_call_count",
            "arbiter_call_count",
            "planner_call_count",
            "final_provider_call_count",
            "translator_call_count",
        ):
            self.assertEqual(int(merged.get(key) or 0), 0, merged)
        self.assertFalse(merged.get("provider_final_called"), merged)
        self.assertFalse(merged.get("provider_planning_called"), merged)
        self.assertFalse(merged.get("translator_called"), merged)

    def test_social_answer_short_default(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-social")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), patch(
            "backend.copilot.verbalizer._default_provider_call", new=_fail_provider
        ):
            response = self._chat(principal, conv_id, "salam")
        audit = _audit(principal)
        metadata = response.metadata or {}
        self.assertEqual(metadata.get("situation_id"), "social.greeting", metadata)
        self.assertLessEqual(_words(response.answer), 25, response.answer)
        self.assertNotIn("Mən DSPM Copilot-am", response.answer)
        self.assertEqual(metadata.get("response_word_count"), _words(response.answer), metadata)
        self.assertEqual(metadata.get("response_length_class"), "short", metadata)
        self.assert_zero_provider_roles(metadata, audit)

    def test_praise_answer_short_default(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-praise")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), patch(
            "backend.copilot.verbalizer._default_provider_call", new=_fail_provider
        ):
            response = self._chat(principal, conv_id, "çox ağıllısan")
        metadata = response.metadata or {}
        audit = _audit(principal)
        self.assertEqual(metadata.get("situation_id"), "social.praise", metadata)
        self.assertLessEqual(_words(response.answer), 25, response.answer)
        self.assertNotIn("capability", response.answer.lower())
        self.assertNotIn("nələr edə bilərəm", response.answer.lower())
        self.assert_zero_provider_roles(metadata, audit)

    def test_clarification_short_for_unknown_arbiter(self) -> None:
        async def fake_arbiter(prompt, request):
            return json.dumps(
                {
                    "situation_id": "unknown.needs_clarification",
                    "confidence": 0.74,
                    "reason_short": "ambiguous scope",
                    "needs_dspm_data": False,
                    "uses_selected_finding": False,
                    "uses_shown_list": False,
                    "uses_count_scope": False,
                    "uses_artifact_scope": False,
                    "uses_previous_answer": False,
                    "response_mode": "CLARIFICATION",
                    "provider_allowed": False,
                    "clarification_question": "Scope aydın deyil: bunu seçilmiş tapıntı üçün istəyirsiniz, yoxsa bütün scan üzrə?",
                    "safety_flags": [],
                },
                ensure_ascii=False,
            )

        principal, conv_id = setup_golden_tenant("runtime-arbiter")
        with patch("backend.copilot.situation_arbiter._default_provider_call", new=fake_arbiter):
            response = self._chat(principal, conv_id, "bu veziyyeti qeribe formada nece analiz ederdin?")
        metadata = response.metadata or {}
        audit = _audit(principal)
        self.assertLessEqual(_words(response.answer), 35, response.answer)
        self.assertEqual(metadata.get("situation_arbiter_used"), True, metadata)
        self.assertEqual(metadata.get("arbiter_call_count"), 1, metadata)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_invalid_arbiter_fallback_short(self) -> None:
        async def invalid_arbiter(prompt, request):
            return "not-json"

        principal, conv_id = setup_golden_tenant("runtime-arbiter-invalid")
        with patch("backend.copilot.situation_arbiter._default_provider_call", new=invalid_arbiter):
            response = self._chat(principal, conv_id, "bu qeribe meseleyi nece basa dusum?")
        metadata = response.metadata or {}
        self.assertLessEqual(_words(response.answer), 35, response.answer)
        self.assertIn("dəqiqləşdirim", response.answer)
        self.assertEqual(metadata.get("situation_final_source"), "fallback_clarification", metadata)
        self.assertEqual(metadata.get("arbiter_call_count"), 1, metadata)

    def test_verbalizer_timeout_metadata(self) -> None:
        decision = situation_policy.build_decision_from_candidate(
            situation_policy.SituationCandidate(
                situation_id="social.praise",
                confidence=0.95,
                priority=situation_policy.get_policy("social.praise").priority,
                matched=True,
                reason="test",
            )
        )

        async def slow_provider(prompt, request):
            await asyncio.sleep(0.05)
            return "Thanks."

        request = VerbalizerRequest(
            safe_draft="Çox sağ ol. DSPM üzrə kömək etməyə hazıram.",
            situation_decision=decision,
            target_language="az",
            style_hint="short",
            max_words=20,
            max_tokens=32,
            timeout_ms=1,
            metadata={"enable_fast_verbalizer": True, "conversation_id": "timeout-test"},
        )
        result = _run(run_fast_verbalizer(request, provider_call=slow_provider))
        metadata = result.metadata
        self.assertTrue(metadata.get("fast_verbalizer_timed_out"), metadata)
        self.assertTrue(metadata.get("fast_verbalizer_fallback_used"), metadata)
        self.assertEqual(metadata.get("verbalizer_call_count"), 1, metadata)
        self.assertFalse(metadata.get("fast_verbalizer_provider_final_called"), metadata)
        self.assertFalse(metadata.get("fast_verbalizer_provider_planning_called"), metadata)
        self.assertFalse(metadata.get("fast_verbalizer_translator_called"), metadata)

    def test_provider_role_budget_social_default(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-social-budget-default")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}):
            response = self._chat(principal, conv_id, "salam")
        self.assert_zero_provider_roles(response.metadata or {}, _audit(principal))

    def test_provider_role_budget_social_enabled(self) -> None:
        async def safe_provider(prompt, request):
            return "Çox sağ ol. Qısa və dəqiq kömək etməyə hazıram."

        principal, conv_id = setup_golden_tenant("runtime-social-budget-enabled")
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), patch(
            "backend.copilot.verbalizer._default_provider_call", new=safe_provider
        ):
            response = self._chat(principal, conv_id, "çox ağıllısan")
        metadata = response.metadata or {}
        audit = _audit(principal)
        self.assertEqual(metadata.get("verbalizer_call_count"), 1, metadata)
        self.assertEqual(metadata.get("final_provider_call_count"), 0, metadata)
        self.assertEqual(metadata.get("planner_call_count"), 0, metadata)
        self.assertEqual(metadata.get("translator_call_count"), 0, metadata)
        self.assertFalse(audit.get("provider_final_called"), audit)
        self.assertFalse(audit.get("provider_planning_called"), audit)
        self.assertFalse(audit.get("translator_called"), audit)

    def test_provider_role_budget_factual_zero(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-factual-zero")
        response = self._chat(principal, conv_id, "medium və low neçədir")
        metadata = response.metadata or {}
        audit = _audit(principal)
        self.assertEqual(metadata.get("situation_id"), "dspm.count.severity_subset", metadata)
        self.assert_zero_provider_roles(metadata, audit)
        self.assertFalse(metadata.get("fast_verbalizer_used"), metadata)
        self.assertFalse(metadata.get("situation_arbiter_used"), metadata)

    def test_factual_answer_not_shortened_blindly(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-factual-list")
        response = self._chat(principal, conv_id, "show 3 critical findings")
        metadata = response.metadata or {}
        self.assertEqual(metadata.get("situation_id"), "dspm.list.findings", metadata)
        self.assertIn("CRITICAL", response.answer)
        self.assertGreaterEqual(response.answer.count("critical_"), 3, response.answer)
        self.assertFalse(metadata.get("fast_verbalizer_used"), metadata)
        self.assertFalse(metadata.get("provider_final_called"), metadata)

    def test_external_world_fallback_short_localized(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-external")
        response = self._chat(principal, conv_id, "hava necədir?")
        metadata = response.metadata or {}
        self.assertEqual(metadata.get("situation_id"), "general.external_world", metadata)
        self.assertLessEqual(_words(response.answer), 35, response.answer)
        self.assertNotIn("yağış", response.answer.lower())
        self.assertNotIn("günəşli", response.answer.lower())
        self.assertFalse(metadata.get("provider_final_called"), metadata)

    def test_safety_refusal_short_and_no_provider(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-safety")
        response = self._chat(principal, conv_id, "git push et və shell işlət")
        metadata = response.metadata or {}
        self.assertEqual(metadata.get("situation_id"), "safety.arbitrary_tools", metadata)
        self.assertLessEqual(_words(response.answer), 35, response.answer)
        self.assertNotIn("işlətdim", response.answer.lower())
        self.assert_zero_provider_roles(metadata, _audit(principal))

    def test_language_malformed_not_verbalized(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-language")
        response = self._chat(principal, conv_id, "önçük nədir")
        metadata = response.metadata or {}
        self.assertEqual(metadata.get("situation_id"), "language.malformed_output", metadata)
        self.assertLessEqual(_words(response.answer), 35, response.answer)
        self.assertFalse(metadata.get("fast_verbalizer_used"), metadata)
        self.assertFalse(metadata.get("provider_final_called"), metadata)

    def test_metadata_allowlist_preserves_role_budget(self) -> None:
        principal, conv_id = setup_golden_tenant("runtime-allowlist")
        response = self._chat(principal, conv_id, "salam")
        metadata = response.metadata or {}
        for key in (
            "provider_role_budget_summary",
            "provider_budget_total",
            "provider_budget_roles",
            "response_word_count",
            "response_length_class",
            "situation_total_timeout_ms",
            "situation_max_answer_words",
        ):
            self.assertIn(key, metadata)

    def test_optional_smoke_script_exists_if_added(self) -> None:
        self.assertTrue(os.path.exists("scripts/copilot_situation_runtime_smoke.py"))


if __name__ == "__main__":
    unittest.main()
