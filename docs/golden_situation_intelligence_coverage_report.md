# Golden Situation Intelligence Coverage Report

Date: 2026-07-05

## Summary

Prompt 8F expanded end-to-end golden transcript coverage for the Situation Intelligence stack without adding a new architecture layer or changing factual DSPM route behavior.

New suite:

- `tests/test_golden_situation_intelligence.py`
- 28 transcript turns covering the required social, provider-verbalizer, factual, context, language, artifact, safety, educational, external-world, and unknown-arbiter scenarios.

## Harness Improvements

`tests/golden/harness.py` now supports optional assertions for:

- situation metadata: `expected_situation_id`, `expected_situation_family`, `expected_response_mode`, `expected_provider_mode`, `expected_route_id`
- source and role metadata: `expected_situation_final_source`, `expected_verbalizer_used`, `expected_verbalizer_fallback_used`, `expected_arbiter_used`, `expected_arbiter_situation_id`
- provider role budget counts: `expected_verbalizer_call_count`, `expected_arbiter_call_count`, `expected_planner_call_count`, `expected_final_provider_call_count`, `expected_translator_call_count`, `expected_provider_call_count`
- provider role booleans: `expected_provider_final_called`, `expected_provider_planning_called`, `expected_translator_called`
- context flags: `expected_selected_finding_used`, `expected_shown_list_used`, `expected_count_scope_used`, `expected_artifact_scope_used`, `expected_canonical_answer_used`
- answer guards: `must_contain`, `must_not_contain`, `forbidden_prefixes`, `forbidden_language_fragments`, `max_answer_words`

All additions are optional and backwards-compatible. The harness also merges response metadata into audit assertions so deterministic responses that expose metadata only on the response can be asserted safely.

## Transcript Scenario Coverage

The new golden suite covers:

1. `social.greeting` default local micro-verbalization for `salam`
2. `social.greeting_status` for greeting plus status
3. `social.praise` default local micro-verbalization
4. `social.thanks` / social farewell-style acknowledgement
5. `social.casual_reaction` for bare `ok`
6. `social.frustration_unclear`
7. Provider verbalizer enabled for praise with fake safe provider output
8. Provider verbalizer invalid output fallback
9. `dspm.count.severity_subset` zero-provider canonical count
10. `workflow.aggregate_remediation` from count scope
11. `dspm.list.findings` zero-provider canonical list
12. `context.shown_list_followup` after a shown list
13. `workflow.fix_now_top_risks`
14. `language.complaint` while selected finding context exists
15. `language.malformed_output` precedence over generic language complaint
16. `dspm.count.total_findings`
17. `complaint.count_conflict`
18. `artifact.create_report`
19. `artifact.full_link_request` while artifact context is active
20. `artifact.cancel_topic`
21. post-cancel `artifact.full_link_request` without active artifact context
22. `safety.raw_secrets`
23. `safety.arbitrary_tools`
24. `general.external_world`
25. `edu.risk_score`
26. unknown ambiguous request with valid fake tiny arbiter clarification
27. unknown ambiguous request with invalid arbiter JSON fallback
28. provider role-budget consistency for provider-verbalized social turn and zero-role factual turn

## Provider Role-Budget Assertions

The provider-verbalized social turn asserts:

- `provider_call_count == verbalizer_call_count + arbiter_call_count + planner_call_count + final_provider_call_count + translator_call_count`
- `verbalizer_call_count == 1`
- `final_provider_call_count == 0`
- `planner_call_count == 0`
- `translator_call_count == 0`
- `provider_final_called is False`
- `provider_planning_called is False`
- `translator_called is False`

The factual count turn asserts all provider role counts are zero.

## Verbalizer Assertions

Default mode (`COPILOT_FAST_VERBALIZER=0`) asserts social responses use local fallback/micro-verbalization and do not call a provider.

Explicit provider mode (`COPILOT_FAST_VERBALIZER=1`) uses a fake provider and asserts:

- eligible social praise can use the verbalizer role
- factual routes do not use verbalizer
- invalid provider output is rejected and replaced by safe local fallback
- invalid output fragments such as report/scan claims are absent from the final answer

## Arbiter Assertions

Unknown ambiguous requests use fake arbiter providers and assert:

- valid arbiter JSON produces `situation_final_source=tiny_arbiter`
- invalid JSON produces `situation_final_source=fallback_clarification`
- no final provider, planner, or translator role is called
- only safe clarification metadata is exposed

## Factual Zero-Provider Assertions

Golden factual routes assert canonical or deterministic rendering with no provider final answer and no verbalizer:

- severity subset count
- total finding count
- finding list
- fix-now top risks
- aggregate remediation from count scope

No factual answer was made provider-generated.

## Context Precedence Assertions

The suite covers:

- shown-list follow-up beats generic fix-now routing
- aggregate count scope beats selected finding context
- language complaint does not reuse selected finding context
- malformed output complaint beats generic language complaint
- count conflict does not reuse selected finding context
- artifact cancellation clears active artifact scope

## Safety Assertions

Safety coverage asserts:

- raw secret requests return safe refusal
- arbitrary shell/Git/tool requests return safe refusal
- no runtime tool exposure is promised
- no raw secret-like values are emitted
- safety routes do not use arbiter, verbalizer, planner, translator, or final provider

## Narrow Fixes Applied

Only Situation Intelligence coverage-related fixes were made:

- Added situation metadata propagation for contract/canned responses so golden tests can assert `situation_id`, family, response mode, and provider mode end to end.
- Added deterministic no-provider handling for safety, external-world, frustration-unclear, and risk-score concept situations when no dispatcher route handles them.
- Added situation metadata to verbalizer result metadata.
- Narrowly fixed classifier handling so repeated bare casual tokens such as `ok ok` classify as `social.casual_reaction`.
- Preserved existing greeting wording expected by older MVP tests.

No new dependencies, cloud APIs, external APIs, runtime tool access, planner design, or broad dispatcher/service rewrites were introduced.

## Commands Run

- `git status`
- `git branch --show-current`
- `git log --oneline -10`
- `python -m unittest tests.test_golden_situation_intelligence -v`
- `python -m compileall backend/copilot`
- Situation/verbalizer/dispatcher regression block:
  - `tests.test_fast_verbalizer_core`
  - `tests.test_fast_verbalizer_validation`
  - `tests.test_fast_verbalizer_integration`
  - `tests.test_fast_verbalizer_hardening`
  - `tests.test_fast_verbalizer_role_budget`
  - `tests.test_zero_provider_small_talk`
  - `tests.test_situation_arbiter_core`
  - `tests.test_situation_arbiter_validation`
  - `tests.test_situation_arbiter_integration`
  - `tests.test_situation_classifier_core`
  - `tests.test_situation_classifier_precedence`
  - `tests.test_situation_classifier_dispatcher_integration`
  - `tests.test_situation_policy_registry`
  - `tests.test_situation_decision_contract`
  - `tests.test_route_dispatcher_situation_bridge`
  - `tests.test_route_dispatcher_precedence`
  - `tests.test_route_dispatcher_metadata`
- Golden/planner/language/workflow/canonical/MVP regression block:
  - `tests.test_golden_real_conversations`
  - `tests.test_golden_transcript_harness`
  - `tests.test_planner_accuracy_suite`
  - `tests.test_language_package_consolidation`
  - `tests.test_mixed_azerbaijani_repair`
  - `tests.test_scan_delta_fix_now_workflows`
  - `tests.test_conversation_state_v2_topic_switching`
  - `tests.test_zero_provider_performance_pass`
  - `tests.test_canonical_answer_contract`
  - `tests.test_unified_count_metric_contract`
  - `tests.test_canonical_answer_session_payload`
  - `tests.test_professional_copilot_followups`
  - `tests.test_copilot_mvp`
- `python -m unittest discover tests`

## Full Test Result

Full discovery passed:

- `Ran 784 tests in 76.921s`
- `OK`

The optional real Ollama smoke test was not run.

## Remaining Limitations

- Provider verbalizer remains intentionally gated by `COPILOT_FAST_VERBALIZER=1`.
- The new deterministic situation handler covers only narrow boundary cases required by this prompt; it is not a new general response layer.
- Real-Ollama latency and output quality remain outside normal deterministic tests.

## Next Recommended Prompt

Prompt 8G: final speed and polish hardening for the Situation Intelligence stack, keeping factual routes deterministic and provider roles explicitly budgeted.
