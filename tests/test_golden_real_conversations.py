from __future__ import annotations

import unittest

from tests.golden.harness import GoldenTurn, GoldenTurnResult, run_golden_transcript


def _assert_absolute_artifact_link(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    # Auth-safe same-origin link: the authenticated UI downloads it with auth
    # headers. Raw absolute 127.0.0.1 links opened in a new tab return
    # {"detail":"Authentication required"} and are a product bug.
    answer = result.response.answer or ""
    testcase.assertRegex(
        answer,
        r"\(/api/v1/copilot/artifacts/[A-Za-z0-9_.-]+(?:\?[A-Za-z0-9_.=&%-]+)?\)",
        f"turn {result.index}: expected clickable artifact link in answer",
    )
    testcase.assertNotIn("http://127.0.0.1:8000", answer, f"turn {result.index}: unauthenticated absolute link")


def _assert_same_artifact_as_first(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    artifact = result.response.artifact or {}
    testcase.assertIn("artifact_id", artifact, f"turn {result.index}: expected artifact metadata")


def _assert_no_credential_only_remediation(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    answer = (result.response.answer or "").lower()
    testcase.assertNotIn("private_key", answer)
    testcase.assertNotIn("api_key", answer)
    testcase.assertNotIn("rotate", answer)
    testcase.assertNotIn("revoke", answer)


def _assert_one_finding_payload(testcase: unittest.TestCase, result: GoldenTurnResult) -> None:
    payload = result.payload or {}
    items = payload.get("items") or []
    testcase.assertEqual(len(items), 1, f"turn {result.index}: expected exactly one finding payload item: {payload}")


class GoldenRealConversationTests(unittest.TestCase):
    def test_pdf_artifact_link_ux_transcript(self):
        result = run_golden_transcript(
            self,
            "pdf-artifact-link-ux",
            [
                GoldenTurn("saalam", expected_contains=["Salam"], expected_provider_call_count=0, expected_language="az"),
                GoldenTurn(
                    "nələr edəbilirsən?",
                    expected_contains=["tapıntı"],
                    expected_provider_call_count=0,
                    expected_language="az",
                ),
                GoldenTurn(
                    "sadəcə high alertlərin məlumatların pdf kimi verəbilərsən?",
                    expected_task_type="artifact_create",
                    expected_contains=["HIGH"],
                    expected_provider_call_count=0,
                    expected_translator_called=False,
                    expected_artifact_scope_used=True,
                    expected_language="az",
                    assert_fn=_assert_absolute_artifact_link,
                ),
                GoldenTurn(
                    "bunu necə yüklüyüm mənə sadəcə linked bir text kimi ver üstünə basanda yüklənsin də",
                    expected_task_type="artifact_link",
                    expected_provider_call_count=0,
                    expected_artifact_scope_used=True,
                    expected_language="az",
                    assert_fn=_assert_same_artifact_as_first,
                ),
                GoldenTurn(
                    "full link ver də",
                    expected_task_type="artifact_link",
                    expected_provider_call_count=0,
                    expected_artifact_scope_used=True,
                    expected_language="az",
                    assert_fn=_assert_absolute_artifact_link,
                ),
                GoldenTurn(
                    "yaxşı bunu boş verək",
                    expected_task_type="cancel_current_topic",
                    expected_provider_call_count=0,
                    expected_artifact_scope_used=False,
                    expected_language="az",
                ),
                GoldenTurn(
                    "full link ver",
                    expected_task_type="artifact_link_missing",
                    expected_contains=["aktiv", "hesabat"],
                    expected_provider_call_count=0,
                    expected_artifact_scope_used=False,
                    expected_language="az",
                ),
            ],
            language="az",
        )
        artifact_id = result.turns[2].response.artifact["artifact_id"]
        self.assertEqual(result.turns[3].response.artifact["artifact_id"], artifact_id)
        self.assertIn(artifact_id, result.turns[4].response.answer)
        self.assertEqual(len(result.turns), 7)
        self.assertNotIn(artifact_id, result.turns[6].response.answer)

    def test_count_correction_and_aggregate_remediation_transcript(self):
        run_golden_transcript(
            self,
            "count-correction-aggregate",
            [
                GoldenTurn(
                    "hal hazırda sistemdə neçə əəd medium və low tapıntı var",
                    expected_task_type="severity_subset_count",
                    expected_contains=["MEDIUM", "LOW"],
                    forbidden_contains=["CRITICAL:", "HIGH:"],
                    expected_answer_type="severity_distribution",
                    expected_metric="severity_distribution_file_level",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="az",
                    expected_payload_answer_type="severity_distribution",
                    expected_payload_metric="severity_distribution_file_level",
                ),
                GoldenTurn(
                    "yox mən səndən sadəcə medium və low soruşdum",
                    expected_task_type="severity_subset_count",
                    expected_contains=["MEDIUM", "LOW"],
                    forbidden_contains=["CRITICAL:", "HIGH:"],
                    expected_provider_call_count=0,
                    expected_count_scope_used=True,
                    expected_language="az",
                ),
                GoldenTurn(
                    "bunlar haqqında nələr edəbilərəm step by step başa sal",
                    expected_task_type="aggregate_scope_remediation",
                    expected_contains=["MEDIUM", "LOW"],
                    expected_provider_call_count=0,
                    expected_count_scope_used=True,
                    expected_selected_finding_used=False,
                    expected_language="az",
                    assert_fn=_assert_no_credential_only_remediation,
                ),
                GoldenTurn(
                    "mənə tapıntı göstər demədim e ümumiyyətlə nə məsləhət görürsən dedim step by step başa sal",
                    expected_task_type="aggregate_scope_remediation",
                    expected_contains=["konkret tapıntı", "MEDIUM"],
                    expected_provider_call_count=0,
                    expected_count_scope_used=True,
                    expected_selected_finding_used=False,
                    expected_language="az",
                    assert_fn=_assert_no_credential_only_remediation,
                ),
                GoldenTurn(
                    "niyə ilk dəfə başa düşmürsən?",
                    expected_task_type="why_misunderstood_previous_request",
                    expected_contains=["MEDIUM", "LOW"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
            ],
            language="az",
        )

    def test_malformed_language_and_language_complaint_transcript(self):
        run_golden_transcript(
            self,
            "malformed-language-complaint",
            [
                GoldenTurn(
                    "önçük nədir və ən sondakı tə nədir?",
                    expected_task_type="malformed_output_complaint",
                    expected_contains=["Önçük Azərbaycan dilində düzgün söz deyil", "tə", "yarımçıq"],
                    forbidden_contains=["DSPM", "Göstərilən 10 nəticə"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
                GoldenTurn(
                    "niyə həm azərbaycan həm ingilis dilində cavab verdin azərbaycan dilində önçük sözü yoxdur",
                    expected_task_type="malformed_output_complaint",
                    expected_contains=["Önçük Azərbaycan dilində düzgün söz deyil"],
                    forbidden_contains=["DSPM", "English"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
                GoldenTurn(
                    "yox e mən sənə deyirəm ki önçük sözü azərbaycan dilində yoxdur sən nə danışırsan?",
                    expected_task_type="malformed_output_complaint",
                    expected_contains=["Önçük Azərbaycan dilində düzgün söz deyil"],
                    forbidden_contains=["DSPM", "Göstərilən 10 nəticə"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
            ],
            language="az",
        )

    def test_count_conflict_and_stale_selected_finding_protection_transcript(self):
        run_golden_transcript(
            self,
            "count-conflict-stale-selection",
            [
                GoldenTurn(
                    "hal hazırda sistemdə neçə ədəd tapıntı var",
                    expected_task_type="count_findings",
                    expected_contains=["file_level_finding_count"],
                    expected_answer_type="finding_count",
                    expected_metric="file_level_finding_count",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="az",
                ),
                GoldenTurn(
                    "192 tapıntıdan neçəsi kritikdir?",
                    expected_task_type="severity_count",
                    expected_contains=["CRITICAL", "file_level_finding_count"],
                    expected_answer_type="severity_count",
                    expected_metric="file_level_finding_count",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="az",
                ),
                GoldenTurn(
                    "random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal",
                    expected_task_type="list_plus_remediation",
                    expected_contains=["CRITICAL", "golden-latest-scan"],
                    expected_provider_call_count=0,
                    expected_language="az",
                    expected_payload_answer_type="step_by_step_remediation",
                    assert_fn=_assert_one_finding_payload,
                ),
                GoldenTurn(
                    "bəs bayaq niyə başqa rəqəm dedin?",
                    expected_task_type="why_previous_answer",
                    expected_contains=["count"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
                GoldenTurn(
                    "nə əlaqə mən belə bir şey etməyini istəmədim axı",
                    expected_task_type="complaint_about_wrong_route",
                    expected_provider_call_count=0,
                    expected_selected_finding_used=False,
                    expected_language="az",
                ),
            ],
            language="az",
        )

    def test_professional_workflows_transcript(self):
        run_golden_transcript(
            self,
            "professional-workflows",
            [
                GoldenTurn(
                    "show 3 critical findings",
                    expected_task_type="critical_findings_list",
                    expected_answer_type="finding_list",
                    expected_metric="file_level_finding_count",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="en",
                    expected_payload_answer_type="finding_list",
                    expected_payload_metric="file_level_finding_count",
                ),
                GoldenTurn(
                    "onlardan ən risklisi hansıdır?",
                    expected_task_type="riskiest_item",
                    expected_answer_type="selected_finding_detail",
                    expected_provider_call_count=0,
                    expected_selected_finding_used=True,
                    expected_language="az",
                    expect_payload=True,
                ),
                GoldenTurn(
                    "əvvəlki cavabı qısa de",
                    expected_task_type="condense_previous",
                    expected_provider_call_count=0,
                    expected_language="az",
                ),
                GoldenTurn(
                    "manager üçün summary ver",
                    expected_task_type="manager_summary",
                    expected_contains=["Biznes"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=True,
                    expected_language="az",
                ),
                GoldenTurn(
                    "technical remediation ver",
                    expected_task_type="technical_remediation",
                    expected_contains=["Skan:", "Metrik:"],
                    expected_provider_call_count=0,
                    expected_selected_finding_used=True,
                    expected_language="az",
                ),
                GoldenTurn(
                    "another one",
                    expected_task_type="severity_findings_list",
                    expected_provider_call_count=0,
                    expected_language="az",
                    expect_payload=True,
                ),
            ],
            language="az",
        )

    def test_scan_delta_and_fix_now_transcript(self):
        run_golden_transcript(
            self,
            "scan-delta-fix-now",
            [
                GoldenTurn(
                    "nə dəyişib?",
                    expected_task_type="scan_delta",
                    expected_contains=["golden-latest-scan", "golden-previous-scan", "file_level_finding_count"],
                    expected_answer_type="scan_delta",
                    expected_metric="file_level_finding_count",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="az",
                    expected_payload_answer_type="scan_delta",
                    expected_payload_metric="file_level_finding_count",
                ),
                GoldenTurn(
                    "ilk nəyi düzəldim?",
                    expected_task_type="fix_now_top_risks",
                    expected_contains=["5", "Skan:", "Metrik: file_level_finding_count"],
                    expected_answer_type="fix_now_top_risks",
                    expected_metric="file_level_finding_count",
                    expected_provider_call_count=0,
                    expected_canonical_answer_used=True,
                    expected_language="az",
                    expected_payload_answer_type="fix_now_top_risks",
                    expected_payload_metric="file_level_finding_count",
                ),
                GoldenTurn(
                    "onlardan ən risklisi hansıdır?",
                    expected_task_type="riskiest_item",
                    expected_provider_call_count=0,
                    expected_selected_finding_used=True,
                    expected_language="az",
                    expect_payload=True,
                ),
                GoldenTurn(
                    "əvvəlki cavabı qısa de",
                    expected_task_type="condense_previous",
                    expected_provider_call_count=0,
                    expected_language="az",
                ),
            ],
            language="az",
        )


if __name__ == "__main__":
    unittest.main()
