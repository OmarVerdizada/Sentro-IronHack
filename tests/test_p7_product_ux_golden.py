"""P7 golden transcript tests for the latest real-chat product bugs.

Replays the failing UI transcript with invariant assertions (no brittle
exact-text matching):

- product idea / features questions answered deterministically and accurately;
- no tokenizer artifacts (▁▁) in final answers;
- navigation requests (including the "findigs" typo) are truthful — no fake
  navigation claims, actionable sidebar instruction instead;
- "how many alerts type we have" answers the type taxonomy, not total count;
- filtering questions answered as product how-to, not refused;
- PDF/report requests emit auth-safe same-origin artifact links;
- Excel/Word/PDF-Composer requests route to the existing Reports features;
- fact-free meta answers are verbalizer-eligible while evidence routes stay
  deterministic and fact-frozen.

All turns run with the provider mocked hard-down (or poisoned), proving the
answers are zero-provider deterministic and never provider-invented.
"""
from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot import provider_health, task_types
from backend.copilot.guardrails import MOJIBAKE_RE, TOKEN_ARTIFACT_RE, clean_answer_text
from backend.copilot.llm_client import LLMError
from backend.copilot.service import handle_chat
from backend.security import Principal
from backend.store import save_scan_history

_FIXTURE_FILES = (
    ("secrets.yaml", "CRITICAL", 99, "password"),
    ("keys.json", "CRITICAL", 95, "private_key"),
    ("hr_payroll.xlsx", "HIGH", 82, "ml_hr_context"),
    ("contacts.csv", "HIGH", 78, "email"),
    ("phones.txt", "MEDIUM", 55, "phone_number"),
    ("notes.md", "LOW", 20, "confidential_keyword"),
)
_EXPECTED_TYPES = sorted({risk_type for _, _, _, risk_type in _FIXTURE_FILES})


def _seed_scan(tenant_id: str, scan_id: str = "scan-p7-golden") -> None:
    save_scan_history(
        tenant_id,
        {
            "scan_id": scan_id,
            "timestamp": "2026-07-01T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(_FIXTURE_FILES), "critical": 2, "high": 2, "medium": 1, "low": 1},
            "files": [
                {
                    "path": f"C:/Data/{name}",
                    "name": name,
                    "source": "local",
                    "findings": [{"type": risk_type, "risk": severity, "description": "Finding", "count": 1}],
                    "permissions": {"score": 0, "issues": []},
                    "risk": {"score": score, "level": severity, "reasons": ["Detected"], "dlp_recommendations": [], "remediation": {"actions": ["Review"]}},
                }
                for name, severity, score, risk_type in _FIXTURE_FILES
            ],
        },
    )


def _run(coro):
    return asyncio.run(coro)


class _GoldenHarness(unittest.TestCase):
    def setUp(self):
        provider_health.reset()
        self._n = 0

    def tearDown(self):
        provider_health.reset()

    def _principal(self, seed: bool = True):
        self._n += 1
        principal = Principal(f"p7g-user-{id(self)}-{self._n}", "analyst", f"p7g-tenant-{id(self)}-{self._n}")
        if seed:
            _seed_scan(principal.tenant_id)
        return principal

    def _chat(self, message, principal, conv=None, provider_text: str | None = None):
        if provider_text is None:
            mock = AsyncMock(side_effect=LLMError("provider down"))
        else:
            mock = AsyncMock(return_value=provider_text)
        with patch("backend.copilot.service.call_ollama", new=mock), \
             patch("backend.copilot.controlled_verbalizer.call_ollama", new=mock), \
             patch("backend.copilot.planner.call_ollama", new=mock):
            return _run(handle_chat(message, principal, conv, None))

    def _assert_clean(self, answer: str):
        self.assertIsNone(MOJIBAKE_RE.search(answer or ""), f"mojibake: {answer!r}")
        self.assertIsNone(TOKEN_ARTIFACT_RE.search(answer or ""), f"token artifact: {answer!r}")


class ProductQuestionsGoldenTests(_GoldenHarness):
    def test_product_main_idea_is_deterministic_and_accurate(self):
        response = self._chat("what is our products main idea", self._principal())
        self.assertEqual(response.task_type, "product_overview")
        self.assertEqual(response.language, "en")
        answer = response.answer.lower()
        self.assertIn("dspm", answer)
        self.assertIn("scan", answer)
        self.assertNotIn("cannot answer", answer)
        self.assertNotIn("not responding", answer)
        self._assert_clean(response.answer)

    def test_product_features_lists_real_sections(self):
        response = self._chat("what our features", self._principal())
        self.assertEqual(response.task_type, "product_features")
        answer = response.answer
        # Real UI sections and Reports exports only — verified in frontend/index.html.
        self.assertIn("Findings", answer)
        self.assertIn("Reports", answer)
        self.assertIn("Excel", answer)
        self._assert_clean(answer)

    def test_filter_question_is_product_howto_not_refusal(self):
        response = self._chat("how you filter the data", self._principal())
        self.assertEqual(response.task_type, "filter_howto")
        answer = response.answer.lower()
        self.assertIn("severity", answer)
        self.assertIn("search", answer)
        self.assertNotIn("cannot answer", answer)
        self.assertNotIn("available dspm data", answer)
        self._assert_clean(response.answer)


class NavigationGoldenTests(_GoldenHarness):
    def test_navigation_with_typo_is_truthful_and_actionable(self):
        response = self._chat("go to findigs page", self._principal())
        self.assertEqual(response.task_type, "navigation_help")
        answer = response.answer
        self.assertIn("Findings", answer)
        self.assertIn("sidebar", answer.lower())
        # Truthful: never claims navigation happened or describes page content.
        self.assertNotIn("navigating", answer.lower())
        self.assertNotIn("here is the findings page", answer.lower())
        self._assert_clean(answer)

    def test_open_reports_page_is_navigation_not_pdf(self):
        response = self._chat("go to reports page", self._principal())
        self.assertEqual(response.task_type, "navigation_help")
        self.assertNotIn("/api/v1/copilot/artifacts/", response.answer)

    def test_plain_show_findings_stays_a_list_route(self):
        # Without "page/tab", "show high findings" remains a data request.
        response = self._chat("show high findings", self._principal())
        self.assertNotEqual(response.task_type, "navigation_help")


class AlertTypesGoldenTests(_GoldenHarness):
    def test_alert_types_question_answers_taxonomy_not_total(self):
        response = self._chat("how many alerts type we have", self._principal())
        self.assertEqual(response.task_type, "alert_types_breakdown")
        answer = response.answer
        for type_name in _EXPECTED_TYPES:
            self.assertIn(type_name, answer)
        self.assertIn(str(len(_EXPECTED_TYPES)), answer)
        # It must not be read as a total findings count.
        self.assertNotIn(f"there are {len(_FIXTURE_FILES)} findings", answer.lower())
        self._assert_clean(answer)

    def test_alert_types_without_scan_is_honest(self):
        response = self._chat("what alert types exist", self._principal(seed=False))
        self.assertEqual(response.task_type, "alert_types_breakdown")
        answer = response.answer.lower()
        self.assertIn("no separate alert-type object", answer)
        self.assertIn("no scan data", answer)

    def test_total_count_question_still_counts(self):
        response = self._chat("how many alerts do we have", self._principal())
        self.assertNotEqual(response.task_type, "alert_types_breakdown")
        self.assertIn(str(len(_FIXTURE_FILES)), response.answer)


class ArtifactLinkGoldenTests(_GoldenHarness):
    def test_pdf_request_emits_auth_safe_relative_link(self):
        response = self._chat("give me a pdf report of the findings", self._principal())
        self.assertEqual(response.task_type, "artifact_create")
        self.assertIn("/api/v1/copilot/artifacts/", response.answer)
        # No raw absolute URL that would open unauthenticated in a new tab.
        self.assertNotIn("http://127.0.0.1", response.answer)
        self.assertNotIn("Authentication required", response.answer)
        self._assert_clean(response.answer)

    def test_excel_request_routes_to_reports_feature(self):
        response = self._chat("export excel workbook of the findings", self._principal())
        self.assertEqual(response.task_type, "reports_feature_help")
        self.assertIn("Export Excel Workbook", response.answer)
        self.assertNotIn("/api/v1/copilot/artifacts/", response.answer)

    def test_word_pack_request_routes_to_reports_feature(self):
        response = self._chat("can you export a word pack report", self._principal())
        self.assertEqual(response.task_type, "reports_feature_help")
        self.assertIn("Export Word Pack", response.answer)

    def test_pdf_composer_request_routes_to_reports_feature(self):
        response = self._chat("open the pdf composer report", self._principal())
        self.assertEqual(response.task_type, "reports_feature_help")
        self.assertIn("PDF Composer", response.answer)


class TokenArtifactGoldenTests(_GoldenHarness):
    def test_clean_answer_text_strips_sentencepiece_marks(self):
        cleaned = clean_answer_text("Our platform ▁▁ scans files ▁ safely.")
        self.assertNotIn("▁", cleaned)
        self.assertIn("scans files", cleaned)

    def test_general_provider_answer_has_no_token_artifacts(self):
        response = self._chat(
            "what is the capital of france",
            self._principal(seed=False),
            provider_text="Paris is the capital. ▁▁",
        )
        self._assert_clean(response.answer)


class FactFreeVerbalizerGoldenTests(_GoldenHarness):
    def test_fact_free_meta_tasks_verbalizer_eligible(self):
        for task in sorted(task_types.FACT_FREE_META_TASKS):
            self.assertIsNone(task_types.verbalizer_block_reason(task), task)

    def test_evidence_tasks_stay_fact_frozen(self):
        # why_previous_answer / count_conflict_explanation can embed real
        # counts, and cancel_current_topic has a contract-tested phrase —
        # all must stay deterministic.
        for task in (
            "severity_count", "severity_findings_list", "alert_types_breakdown", "list",
            "why_previous_answer", "count_conflict_explanation", "cancel_current_topic",
        ):
            self.assertEqual(task_types.verbalizer_block_reason(task), "structured_renderer_required", task)

    def test_poisoned_provider_cannot_invent_counts(self):
        # Evidence question with a provider that returns invented numbers:
        # the real count must win.
        principal = self._principal()
        response = self._chat(
            "how many high alerts do we have",
            principal,
            provider_text="You have 4713 high alerts.",
        )
        self.assertNotIn("4713", response.answer)
        self.assertIn("2", response.answer)


class RealTranscriptRegressionTests(_GoldenHarness):
    def test_full_latest_transcript_end_to_end(self):
        principal = self._principal()
        conv = None
        expectations = [
            ("what is our products main idea", "product_overview"),
            ("what our features", "product_features"),
            ("go to findigs page", "navigation_help"),
            ("how many alerts type we have", "alert_types_breakdown"),
            ("how you filter the data", "filter_howto"),
            ("give me a pdf report of the findings", "artifact_create"),
        ]
        for message, expected_task in expectations:
            response = self._chat(message, principal, conv)
            conv = response.conversation_id
            self.assertEqual(response.task_type, expected_task, message)
            self.assertEqual(response.language, "en", message)
            self._assert_clean(response.answer)
            self.assertFalse((response.metadata or {}).get("provider_final_called"), message)


if __name__ == "__main__":
    unittest.main()
