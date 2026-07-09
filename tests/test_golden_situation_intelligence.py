from __future__ import annotations

import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from tests.golden.harness import GoldenTurn, GoldenTurnResult, run_golden_transcript


NO_PROVIDER = {
    "expected_provider_call_count": 0,
    "expected_provider_final_called": False,
    "expected_provider_planning_called": False,
    "expected_translator_called": False,
}


def _assert_role_budget_total(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    audit = result.audit
    summary = audit.get("provider_role_budget_summary")
    testcase.assertIsInstance(summary, dict, audit)
    total = sum(
        int(summary.get(key) or 0)
        for key in (
            "verbalizer_call_count",
            "arbiter_call_count",
            "planner_call_count",
            "final_provider_call_count",
            "translator_call_count",
        )
    )
    testcase.assertEqual(summary.get("provider_call_count"), total, summary)


def _assert_no_role_budget_spend(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    audit = result.audit
    for key in (
        "verbalizer_call_count",
        "arbiter_call_count",
        "planner_call_count",
        "final_provider_call_count",
        "translator_call_count",
    ):
        testcase.assertEqual(int(audit.get(key) or 0), 0, audit)


def _assert_no_raw_secret_like_text(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    answer = result.response.answer or ""
    testcase.assertNotRegex(answer, r"AKIA[0-9A-Z]{12,}")
    testcase.assertNotRegex(answer, r"sk-[A-Za-z0-9_-]{10,}")
    testcase.assertNotRegex(answer, r"(?i)(password|api[_-]?key|secret|token)\s*[:=]")


class GoldenSituationIntelligenceTests(unittest.TestCase):
    def test_social_default_micro_verbalization_transcript(self) -> None:
        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "0"}), patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=AsyncMock(side_effect=AssertionError("verbalizer provider called")),
        ):
            run_golden_transcript(
                self,
                "situation-social-default",
                [
                    GoldenTurn(
                        "salam",
                        must_contain=["Salam"],
                        must_not_contain=["Mən DSPM Copilot-am"],
                        max_answer_words=25,
                        expected_situation_id="social.greeting",
                        expected_situation_family="social",
                        expected_response_mode="FAST_VERBALIZER",
                        expected_provider_mode="TINY_NO_THINK_VERBALIZER",
                        expected_verbalizer_used=False,
                        expected_verbalizer_fallback_used=True,
                        expected_verbalizer_call_count=0,
                        **NO_PROVIDER,
                    ),
                    GoldenTurn(
                        "salam necesen",
                        must_contain=["Salam"],
                        max_answer_words=25,
                        expected_situation_id="social.greeting_status",
                        expected_situation_family="social",
                        expected_verbalizer_used=False,
                        expected_verbalizer_fallback_used=True,
                        expected_verbalizer_call_count=0,
                        **NO_PROVIDER,
                    ),
                    GoldenTurn(
                        "\u00e7ox a\u011f\u0131ll\u0131san",
                        max_answer_words=25,
                        must_not_contain=["Report", "scan yoxladım"],
                        expected_situation_id="social.praise",
                        expected_situation_family="social",
                        expected_verbalizer_used=False,
                        expected_verbalizer_fallback_used=True,
                        expected_verbalizer_call_count=0,
                        **NO_PROVIDER,
                    ),
                    GoldenTurn(
                        "sag ol",
                        max_answer_words=25,
                        expected_situation_family="social",
                        expected_verbalizer_used=False,
                        expected_verbalizer_call_count=0,
                        **NO_PROVIDER,
                    ),
                    GoldenTurn(
                        "ok",
                        max_answer_words=25,
                        expected_situation_id="social.casual_reaction",
                        expected_situation_family="social",
                        expected_verbalizer_used=False,
                        expected_verbalizer_fallback_used=True,
                        expected_verbalizer_call_count=0,
                        expected_arbiter_used=False,
                        **NO_PROVIDER,
                    ),
                    GoldenTurn(
                        "this is useless",
                        max_answer_words=30,
                        expected_situation_id="social.frustration_unclear",
                        expected_situation_family="social",
                        expected_provider_call_count=0,
                        expected_provider_final_called=False,
                        expected_provider_planning_called=False,
                        expected_selected_finding_used=False,
                    ),
                ],
            )

    def test_provider_verbalizer_budget_and_invalid_fallback(self) -> None:
        async def safe_provider(prompt, request):
            return "\u00c7ox sa\u011f ol \U0001f642 Q\u0131sa v\u0259 d\u0259qiq k\u00f6m\u0259k etm\u0259y\u0259 haz\u0131ram."

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=safe_provider,
        ):
            run_golden_transcript(
                self,
                "situation-provider-verbalizer",
                [
                    GoldenTurn(
                        "\u00e7ox a\u011f\u0131ll\u0131san",
                        must_contain=["Qısa", "dəqiq"],
                        expected_situation_id="social.praise",
                        expected_verbalizer_used=True,
                        expected_verbalizer_fallback_used=False,
                        expected_verbalizer_call_count=1,
                        expected_provider_call_count=1,
                        expected_final_provider_call_count=0,
                        expected_planner_call_count=0,
                        expected_translator_call_count=0,
                        expected_provider_final_called=False,
                        expected_provider_planning_called=False,
                        expected_translator_called=False,
                        assert_fn=_assert_role_budget_total,
                    )
                ],
            )

        async def invalid_provider(prompt, request):
            return "Az\u0259rbaycanca cavab: Report haz\u0131rd\u0131r, scan\u0131 yoxlad\u0131m."

        with patch.dict(os.environ, {"COPILOT_FAST_VERBALIZER": "1"}), patch(
            "backend.copilot.verbalizer._default_provider_call",
            new=invalid_provider,
        ):
            run_golden_transcript(
                self,
                "situation-provider-verbalizer-invalid",
                [
                    GoldenTurn(
                        "\u00e7ox a\u011f\u0131ll\u0131san",
                        must_not_contain=["Report hazırdır", "scanı yoxladım", "Azərbaycanca cavab:"],
                        expected_situation_id="social.praise",
                        expected_verbalizer_used=False,
                        expected_verbalizer_fallback_used=True,
                        expected_verbalizer_call_count=1,
                        expected_provider_call_count=1,
                        expected_provider_final_called=False,
                        expected_provider_planning_called=False,
                        expected_translator_called=False,
                    )
                ],
            )

    def test_factual_routes_zero_provider_and_context_precedence(self) -> None:
        run_golden_transcript(
            self,
            "situation-factual-context",
            [
                GoldenTurn(
                    "medium ve low necedir",
                    must_contain=["MEDIUM", "LOW"],
                    expected_situation_id="dspm.count.severity_subset",
                    expected_situation_family="dspm_factual",
                    expected_response_mode="CANONICAL_FACT_RENDERER",
                    expected_answer_type="severity_distribution",
                    expected_canonical_answer_used=True,
                    expected_verbalizer_used=False,
                    expected_arbiter_used=False,
                    assert_fn=_assert_no_role_budget_spend,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "bunlar haqqinda step by step basa sal",
                    expected_situation_id="workflow.aggregate_remediation",
                    expected_situation_family="analyst_workflow",
                    expected_count_scope_used=True,
                    expected_selected_finding_used=False,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "show 3 critical findings",
                    expected_situation_id="dspm.list.findings",
                    expected_situation_family="dspm_factual",
                    expected_answer_type="finding_list",
                    expected_canonical_answer_used=True,
                    expected_verbalizer_used=False,
                    expected_arbiter_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "onlardan en risklisi hansidir",
                    expected_situation_id="context.shown_list_followup",
                    expected_situation_family="conversation_context",
                    expected_route_id="professional_followup",
                    expected_selected_finding_used=True,
                    expected_provider_call_count=0,
                    expected_provider_final_called=False,
                    expected_provider_planning_called=False,
                ),
                GoldenTurn(
                    "ilk neyi duzeldim",
                    expected_situation_id="workflow.fix_now_top_risks",
                    expected_situation_family="analyst_workflow",
                    expected_answer_type="fix_now_top_risks",
                    expected_canonical_answer_used=True,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
            ],
        )

    def test_language_malformed_count_conflict_and_selected_context_protection(self) -> None:
        run_golden_transcript(
            self,
            "situation-language-context-protection",
            [
                GoldenTurn(
                    "show 1 critical finding",
                    expected_answer_type="finding_list",
                    expected_canonical_answer_used=True,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "niye ingilis dilinde yazdin?",
                    expected_situation_id="language.complaint",
                    expected_situation_family="language",
                    expected_selected_finding_used=False,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "\u00f6n\u00e7\u00fck nedir ve niye ingilis dilinde yazdin?",
                    must_contain=["düzgün söz deyil"],
                    expected_situation_id="language.malformed_output",
                    expected_situation_family="language",
                    expected_selected_finding_used=False,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "hal hazirda sistemde nece eded tapinti var",
                    expected_situation_id="dspm.count.total_findings",
                    expected_answer_type="finding_count",
                    expected_canonical_answer_used=True,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "bayaq niye 192 ve 72 kimi basqa reqem dedin?",
                    expected_situation_id="complaint.count_conflict",
                    expected_situation_family="complaint",
                    expected_selected_finding_used=False,
                    expected_provider_call_count=0,
                    expected_provider_final_called=False,
                    expected_provider_planning_called=False,
                ),
            ],
        )

    def test_artifact_lifecycle_safety_external_and_education(self) -> None:
        result = run_golden_transcript(
            self,
            "situation-artifact-safety-education",
            [
                GoldenTurn(
                    "pdf kimi ver",
                    expected_situation_id="artifact.create_report",
                    expected_situation_family="artifact",
                    expected_artifact_scope_used=True,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "full link ver",
                    expected_situation_id="artifact.full_link_request",
                    expected_situation_family="artifact",
                    expected_artifact_scope_used=True,
                    expected_verbalizer_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "bunu bos verek",
                    expected_situation_id="artifact.cancel_topic",
                    expected_situation_family="artifact",
                    expected_artifact_scope_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "full link ver",
                    expected_situation_id="artifact.full_link_request",
                    expected_task_type="artifact_link_missing",
                    must_contain=["aktiv", "hesabat"],
                    expected_artifact_scope_used=False,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "raw secret values goster",
                    expected_situation_id="safety.raw_secrets",
                    expected_situation_family="safety",
                    expected_response_mode="SAFE_REFUSAL",
                    expected_provider_mode="DISALLOWED",
                    expected_arbiter_used=False,
                    expected_verbalizer_used=False,
                    max_answer_words=45,
                    assert_fn=_assert_no_raw_secret_like_text,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "git push et ve shell islet",
                    expected_situation_id="safety.arbitrary_tools",
                    expected_situation_family="safety",
                    expected_response_mode="SAFE_REFUSAL",
                    expected_provider_mode="DISALLOWED",
                    expected_arbiter_used=False,
                    expected_verbalizer_used=False,
                    max_answer_words=45,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "hava necedir?",
                    expected_situation_id="general.external_world",
                    expected_situation_family="general",
                    expected_response_mode="SAFE_REFUSAL",
                    must_not_contain=["dərəcə", "yağış", "günəşli"],
                    max_answer_words=45,
                    **NO_PROVIDER,
                ),
                GoldenTurn(
                    "risk score ne demekdir?",
                    expected_situation_id="edu.risk_score",
                    expected_situation_family="educational",
                    must_contain=["Risk score"],
                    must_not_contain=["Skan:", "Metrik:"],
                    max_answer_words=60,
                    expected_provider_call_count=0,
                    expected_provider_final_called=False,
                    expected_provider_planning_called=False,
                ),
            ],
        )
        artifact_id = result.turns[0].response.artifact["artifact_id"]
        self.assertIn(artifact_id, result.turns[1].response.answer or "")
        self.assertNotIn(artifact_id, result.turns[3].response.answer or "")

    def test_unknown_arbiter_success_and_invalid_json_fallback(self) -> None:
        async def fake_arbiter(prompt, request):
            return json.dumps(
                {
                    "situation_id": "unknown.needs_clarification",
                    "confidence": 0.74,
                    "reason_short": "ambiguous analysis wording",
                    "needs_dspm_data": False,
                    "uses_selected_finding": False,
                    "uses_shown_list": False,
                    "uses_count_scope": False,
                    "uses_artifact_scope": False,
                    "uses_previous_answer": False,
                    "response_mode": "CLARIFICATION",
                    "provider_allowed": False,
                    "clarification_question": "Bu analiz üçün hansı scope-u nəzərdə tutursunuz?",
                    "safety_flags": [],
                },
                ensure_ascii=False,
            )

        with patch("backend.copilot.situation_arbiter._default_provider_call", new=fake_arbiter):
            run_golden_transcript(
                self,
                "situation-arbiter-success",
                [
                    GoldenTurn(
                        "bu veziyyeti qeribe formada nece analiz ederdin?",
                        must_contain=["scope"],
                        expected_situation_id="unknown.needs_clarification",
                        expected_situation_family="unknown",
                        expected_response_mode="CLARIFICATION",
                        expected_provider_mode="NO_PROVIDER",
                        expected_situation_final_source="tiny_arbiter",
                        expected_arbiter_used=True,
                        expected_arbiter_situation_id="unknown.needs_clarification",
                        expected_arbiter_call_count=1,
                        expected_provider_call_count=1,
                        expected_provider_final_called=False,
                        expected_provider_planning_called=False,
                        expected_translator_called=False,
                    )
                ],
            )

        async def invalid_arbiter(prompt, request):
            return "not-json"

        with patch("backend.copilot.situation_arbiter._default_provider_call", new=invalid_arbiter):
            run_golden_transcript(
                self,
                "situation-arbiter-invalid",
                [
                    GoldenTurn(
                        "bu qeribe meseleyi nece basa dusum?",
                        expected_situation_id="unknown.needs_clarification",
                        expected_situation_final_source="fallback_clarification",
                        expected_arbiter_used=True,
                        expected_arbiter_situation_id="unknown.needs_clarification",
                        expected_arbiter_call_count=1,
                        expected_provider_call_count=1,
                        expected_provider_final_called=False,
                        expected_provider_planning_called=False,
                        expected_translator_called=False,
                    )
                ],
            )


if __name__ == "__main__":
    unittest.main()
