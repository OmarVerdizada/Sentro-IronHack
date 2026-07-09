# SituationDecision Contract and Policy Registry Report

Date: 2026-07-04
Branch: `copilotv2`

## What Was Added

Added a typed Situation Intelligence foundation in:

- `backend/copilot/situation_policy.py`

This is a policy/contract layer only. It does not classify raw user text, call providers, execute tools, inspect scan data, render user answers, implement the AI arbiter, implement a verbalizer, rewrite `RouteDispatcher`, or move routes.

## Enums and Typed Objects

Enums added:

- `SituationFamily`
- `SituationId`
- `ResponseMode`
- `ProviderMode`
- `ContextUse`
- `EvidenceRequirement`

Typed contracts added:

- `SpeedBudget`
- `ContextPolicy`
- `ProviderPolicy`
- `EvidencePolicy`
- `FallbackPolicy`
- `SituationPolicy`
- `SituationCandidate`
- `SituationDecision`

`SituationDecision` exposes safe helpers:

- `to_audit_metadata()`
- `to_route_metadata()`
- `is_zero_provider()`
- `allows_context(context_name)`
- `requires_canonical_answer()`

Audit metadata intentionally does not include raw user text by default.

## Registry Coverage

The central registry is `SITUATION_POLICIES`.

Registered policy count: `103`.

Registry helpers:

- `get_policy(situation_id)`
- `maybe_get_policy(situation_id)`
- `list_policies()`
- `policies_by_family(family)`
- `validate_policy_registry()`
- `build_decision_from_candidate(candidate, candidates=None)`

The registry covers every minimum situation id requested for social, capability, factual DSPM, analyst workflow, conversation context, complaint, artifact, language, educational, general, safety, and unknown families.

## Route-ID Compatibility Bridge

Added route compatibility helpers:

- `situation_from_route_id(route_id, metadata=None)`
- `decision_from_route_decision(route_decision)`
- `route_situation_metadata(route_decision)`

Known mappings include:

- `malformed_output_complaint` -> `language.malformed_output`
- `language_complaint` -> `language.complaint`
- `cancel_or_reset_topic` -> `artifact.cancel_topic`
- `artifact_link_or_download_help` -> artifact create/link policy based on route metadata
- `previous_answer_rerender_or_condense` -> previous-answer translate/condense policy
- `count_conflict_or_why_previous_answer` -> count-conflict or why-answered policy
- `wrong_route_complaint` -> wrong-route or `ne elaqe` policy
- `aggregate_scope_remediation` -> `workflow.aggregate_remediation`
- `scan_delta_or_what_changed` -> `workflow.scan_delta`
- `fix_now_top_risks` -> `workflow.fix_now_top_risks`
- selected professional follow-ups -> workflow/context/DSPM policy when metadata is specific enough

Uncertain mappings return `None` instead of guessing.

## Additive Metadata Integration

`RouteDispatcher` behavior was not rewritten. `decision_metadata()` now appends safe situation fields when a route maps cleanly:

- `situation_id`
- `situation_family`
- `situation_confidence`
- `situation_response_mode`
- `situation_provider_mode`
- `situation_speed_budget_ms`
- `situation_canonical_required`
- `situation_evidence_required`

Existing `route_*`, provider, translator, selected-finding, count-scope, artifact-scope, and canonical-answer metadata remains intact.

## Invariants

Provider invariants:

- `NO_PROVIDER` and `DISALLOWED` policies cannot allow provider, planner, final answer, or verbalizer roles.
- safety policies are `NO_PROVIDER` or `DISALLOWED`.
- `unknown.needs_ai_arbiter` allows classifier-only provider mode and disallows final answer.

Evidence/canonical invariants:

- canonical answer required implies `REQUIRED` or `REQUIRED_CANONICAL` evidence.
- all `dspm.*` factual policies require evidence or canonical answer.
- factual DSPM policies do not allow provider final answers.
- fix-now and scan-delta policies require canonical evidence because the current workflows already use canonical answers.

## Tests Added

New tests:

- `tests/test_situation_policy_registry.py`
- `tests/test_situation_decision_contract.py`
- `tests/test_route_dispatcher_situation_bridge.py`

Coverage includes:

- required situation-id registry coverage;
- registry validation;
- provider/no-provider invariants;
- safety provider disallow policy;
- factual DSPM evidence policy;
- canonical requirement invariant;
- candidate-to-decision builder;
- count policy;
- artifact full-link policy;
- unknown classifier policy;
- route-id mapping;
- route-decision bridge and safe audit metadata;
- additive `RouteDispatcher` situation metadata.

## Commands Run

```powershell
git status
git branch --show-current
git log --oneline -10
python -m unittest tests.test_situation_policy_registry -v
python -m unittest tests.test_situation_decision_contract -v
python -m unittest tests.test_route_dispatcher_situation_bridge -v
python -m compileall backend/copilot
python -m unittest tests.test_route_dispatcher_precedence -v
python -m unittest tests.test_route_dispatcher_metadata -v
python -m unittest tests.test_golden_real_conversations -v
python -m unittest tests.test_golden_transcript_harness -v
python -m unittest tests.test_planner_accuracy_suite -v
python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair -v
python -m unittest tests.test_scan_delta_fix_now_workflows -v
python -m unittest tests.test_conversation_state_v2_topic_switching -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest discover tests
```

## Full Test Result

Final targeted results:

- `python -m compileall backend/copilot`: exit code 0.
- `tests.test_situation_policy_registry`: `Ran 9 tests ... OK`.
- `tests.test_situation_decision_contract`: `Ran 4 tests ... OK`.
- `tests.test_route_dispatcher_situation_bridge`: `Ran 1 test ... OK`.
- `tests.test_route_dispatcher_precedence`: `Ran 9 tests ... OK`.
- `tests.test_route_dispatcher_metadata`: `Ran 3 tests ... OK`.
- `tests.test_golden_real_conversations`: `Ran 6 tests ... OK`.
- `tests.test_golden_transcript_harness`: `Ran 1 test ... OK`.
- `tests.test_planner_accuracy_suite`: `Ran 5 tests ... OK`.
- language package + mixed Azerbaijani repair: `Ran 10 tests ... OK`.
- scan delta/fix-now: `Ran 9 tests ... OK`.
- ConversationState v2: `Ran 9 tests ... OK`.
- zero-provider performance pass: `Ran 5 tests ... OK`.
- canonical answer/metric/session payload group: `Ran 7 tests ... OK`.
- professional follow-ups: `Ran 12 tests ... OK`.

Full discovery:

```text
python -m unittest discover tests
Ran 710 tests in 67.988s
OK
```

## Remaining Limitations

- This is not yet a deterministic situation classifier.
- This is not the tiny no-think AI arbiter.
- This is not the fast AI verbalizer.
- Context policy is represented but not broadly enforced across all runtime branches yet.
- Existing route execution still lives in `service.py` and current route modules.
- Some future situation ids from the 8A taxonomy are intentionally not registered yet; only the required first useful set is covered.

## Next Recommended Prompt

Prompt 8C: deterministic situation classifier, using this registry as the policy authority and returning `SituationDecision` without changing provider budgets.

## Safety Notes

- No dependencies added.
- No cloud or external APIs added.
- No provider calls added.
- No runtime shell/Git/file/browser/MCP/code-execution tools exposed.
- No raw secrets or sensitive values stored in the policy/decision audit metadata.
- No push performed.
- `main` was not touched.
