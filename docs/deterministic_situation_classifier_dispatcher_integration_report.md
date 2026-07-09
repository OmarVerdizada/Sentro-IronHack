# Deterministic Situation Classifier + Dispatcher Integration Report

Date: 2026-07-04
Branch: copilotv2

## What Was Added

- Added `backend/copilot/situation_classifier.py`.
- Added deterministic `SituationClassificationContext`.
- Added `classify_situation`, `classify_message_situation`, `build_situation_candidates`, and `choose_situation_candidate`.
- Added ranked `SituationCandidate` construction for high-confidence Situation Intelligence families.
- Extended safe `SituationDecision` route/audit metadata with classifier fields.
- Integrated classifier metadata additively into the existing service dispatch boundary.
- Added a narrow deterministic canned praise response so high-confidence social praise does not need provider fallback.

## What This Is Not

This is not the AI arbiter, fast AI verbalizer, or a RouteDispatcher rewrite.

The classifier only returns `SituationDecision` metadata using `situation_policy.py` as policy authority. It does not call providers, translators, tools, scan readers, or artifact readers, and it does not generate final user answers.

## Policy Registry Usage

Detection remains separate from policy:

1. The classifier builds deterministic `SituationCandidate` objects.
2. `choose_situation_candidate` ranks candidates by safety/precedence, registry priority, and confidence.
3. `build_decision_from_candidate` loads the authoritative policy from `situation_policy.py`.

No policy definitions were duplicated in the classifier.

## Covered Families

Implemented high-confidence deterministic detection for:

- social
- capability
- language
- complaint
- artifact
- dspm_factual
- analyst_workflow
- conversation_context
- educational
- general
- safety
- unknown fallback

The classifier intentionally does not deeply implement every policy id; it covers the required 8C high-confidence set first.

## Ranking And Precedence

Implemented precedence for:

- safety over all non-safety situations;
- malformed/invalid output over generic language complaint;
- language complaint over selected-finding context;
- count conflict over selected-finding context;
- artifact cancel over artifact link/reuse;
- shown-list follow-up over whole-scan fix-now;
- aggregate count scope over selected finding when count scope exists;
- unknown fallback when no high-confidence deterministic candidate exists.

## Dispatcher And Service Integration

Integration is additive:

- `service.py` calls the classifier at the existing `RouteDispatchContext` boundary.
- Existing `RouteDispatcher` still decides early route execution.
- When a route fires, classifier metadata is carried inside the existing `RouteDecision.metadata` and merged by `route_dispatcher.decision_metadata`.
- Existing route metadata is preserved.
- Route-id compatibility metadata from Prompt 8B still wins for route-owned situation ids.

## Metadata Fields

Added safe metadata fields:

- `situation_classifier_used`
- `situation_id`
- `situation_family`
- `situation_confidence`
- `situation_reason`
- `situation_signals`
- `situation_response_mode`
- `situation_provider_mode`
- `situation_zero_provider`
- `situation_candidates`
- `situation_conflict_detected`
- `situation_fallback_needed`
- `situation_classifier_latency_ms`

Audit metadata does not include raw user text, raw finding details, raw scan data, or secret values.

## Provider Budget Impact

No provider calls, translator calls, planner calls, external APIs, dependencies, or provider budget changes were added by the classifier.

The classifier itself is always zero-provider. The returned `SituationDecision` still reflects the policy registry's future provider mode where applicable.

## Tests Added

- `tests/test_situation_classifier_core.py`
- `tests/test_situation_classifier_precedence.py`
- `tests/test_situation_classifier_dispatcher_integration.py`

## Commands Run

- `git status`
- `git branch --show-current`
- `git log --oneline -10`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_situation_classifier_core -v`
- `python -m unittest tests.test_situation_classifier_precedence -v`
- `python -m unittest tests.test_situation_classifier_dispatcher_integration -v`
- `python -m unittest tests.test_situation_policy_registry -v`
- `python -m unittest tests.test_situation_decision_contract -v`
- `python -m unittest tests.test_route_dispatcher_situation_bridge -v`
- `python -m unittest tests.test_route_dispatcher_precedence -v`
- `python -m unittest tests.test_route_dispatcher_metadata -v`
- `python -m unittest tests.test_golden_real_conversations -v`
- `python -m unittest tests.test_golden_transcript_harness -v`
- `python -m unittest tests.test_planner_accuracy_suite -v`
- `python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair -v`
- `python -m unittest tests.test_scan_delta_fix_now_workflows -v`
- `python -m unittest tests.test_conversation_state_v2_topic_switching -v`
- `python -m unittest tests.test_zero_provider_performance_pass -v`
- `python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v`
- `python -m unittest tests.test_professional_copilot_followups -v`
- `python -m unittest discover tests`

## Full Test Result

All targeted commands passed.

Full discovery result:

`Ran 733 tests in 65.753s - OK`

## Remaining Limitations

- The classifier is intentionally regex/token based for high-confidence cases only.
- Unknown and multi-intent handling is only a deterministic placeholder for Prompt 8D.
- Classifier metadata is integrated at the service dispatch boundary; broader non-dispatch planner paths are not execution-driven by `SituationDecision` yet.
- The classifier does not enforce context policy at execution time; that remains for a future prompt.

## Next Recommended Prompt

Prompt 8D: tiny no-think arbiter for low-confidence or conflicting deterministic situation candidates.
