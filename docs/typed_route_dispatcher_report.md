# Typed RouteDispatcher Report

Date: 2026-07-03
Branch: `copilotv2`

## Summary

Added a lightweight typed RouteDispatcher for early deterministic Copilot routes. The dispatcher decides route precedence and provider allowance; existing `service.py` handlers still execute rendering, evidence lookup, session updates, and canonical answer construction.

No runtime shell, Git, file, browser, MCP, or code-execution tools were added. No cloud APIs or dependencies were added.

## RouteDispatcher Design

New module:

- `backend/copilot/route_dispatcher.py`

Typed objects:

- `RouteSignal`
- `RouteCandidate`
- `RouteDecision`
- `RouteHandlerSpec`
- `RouteDispatchContext`
- `RoutePriority`

The dispatcher:

- builds deterministic route candidates;
- sorts matched candidates by explicit priority;
- returns one `RouteDecision`;
- records route reason, route signals, handler name, provider allowance, translator allowance, and context-scope flags;
- never calls provider, translator, tools, filesystem, browser, Git, MCP, or code execution.

## Priority Table

- P100 `malformed_output_complaint`
- P95 `language_complaint`
- P90 `cancel_or_reset_topic`
- P88 `artifact_link_or_download_help`
- P86 `previous_answer_rerender_or_condense`
- P84 `count_conflict_or_why_previous_answer`
- P82 `wrong_route_complaint`
- P80 `aggregate_scope_remediation`
- P78 `scan_delta_or_what_changed`
- P76 `fix_now_top_risks`
- P74 `professional_followup`
- P70 `deterministic_contract_route`
- P60 `canned_response`
- P50 `structured_ai_planner_candidate`
- P40 `legacy_provider_fallback`

## Migrated / Wrapped Detectors

Wrapped behind the typed dispatcher:

- malformed output complaint;
- language complaint;
- cancel/reset topic;
- artifact create/link/download help;
- previous-answer re-render;
- previous-answer condense;
- count conflict / why previous answer;
- wrong-route complaint;
- aggregate scope remediation;
- scan delta / what changed;
- fix-now top risks;
- professional follow-ups;
- severity subset count and general topic switch as deterministic contract/repair routes.

Service execution remains in `backend/copilot/service.py` to avoid a broad rewrite.

## Metadata / Audit Fields

Dispatched deterministic routes now add safe response metadata and audit fields:

- `route_dispatcher_used`
- `route_id`
- `route_priority`
- `route_reason`
- `route_signals`
- `route_handler_name`
- `provider_allowed`
- `translator_allowed`
- `selected_finding_used`
- `count_scope_used`
- `artifact_scope_used`
- `canonical_answer_expected`

Provider budget fields remain asserted:

- `provider_call_count == 0`
- `provider_planning_called == false`
- `provider_final_called == false`
- `translator_called == false`

## Tests Added

- `tests/test_route_dispatcher_precedence.py`
- `tests/test_route_dispatcher_metadata.py`

Coverage includes:

- malformed beats language complaint;
- language complaint beats selected finding;
- cancel beats artifact/finding context;
- artifact link only reuses active artifact and clarifies after cancel;
- count conflict beats selected finding;
- aggregate scope beats selected finding;
- shown-list `onlardan` beats whole-scan fix-now;
- whole-scan fix-now route;
- scan delta route;
- route metadata presence;
- deterministic dispatched routes stay zero-provider.

## Files Changed

- `backend/copilot/route_dispatcher.py`
- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `tests/test_route_dispatcher_precedence.py`
- `tests/test_route_dispatcher_metadata.py`
- `docs/typed_route_dispatcher_report.md`

## Commands Run

```powershell
python -m unittest tests.test_route_dispatcher_metadata -v
python -m unittest tests.test_route_dispatcher_precedence -v
python -m compileall backend/copilot
python -m unittest tests.test_golden_real_conversations -v
python -m unittest tests.test_golden_transcript_harness -v
python -m unittest tests.test_planner_accuracy_suite -v
python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair -v
python -m unittest tests.test_scan_delta_fix_now_workflows -v
python -m unittest tests.test_conversation_state_v2_topic_switching -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m compileall backend/copilot
python -m unittest discover tests
```

## Full Test Result

Final targeted results:

- `python -m compileall backend/copilot`: exit code 0.
- `tests.test_route_dispatcher_precedence`: `Ran 9 tests ... OK`.
- `tests.test_route_dispatcher_metadata`: `Ran 3 tests ... OK`.
- Golden real conversations: `Ran 6 tests ... OK`.
- Golden harness: `Ran 1 test ... OK`.
- Planner accuracy: `Ran 5 tests ... OK`.
- Language package + mixed Azerbaijani repair: `Ran 10 tests ... OK`.
- Scan delta/fix-now: `Ran 9 tests ... OK`.
- ConversationState v2: `Ran 9 tests ... OK`.
- Zero-provider performance pass: `Ran 5 tests ... OK`.
- Canonical answer/metric/session payload group: `Ran 7 tests ... OK`.
- Professional follow-ups: `Ran 12 tests ... OK`.

Full discovery:

```text
python -m unittest discover tests
Ran 696 tests in 68.255s
OK
```

## Remaining Legacy Route Passes

- `service.py` still contains the prior sequential detector block as fallback for non-dispatched or legacy routes.
- Contract-route, canned-response, structured planner, and provider fallback execution remain in the existing service flow.
- Selected-finding detail routes are not fully moved into the dispatcher; the dispatcher only guards early deterministic precedence.

## Remaining Limitations

- The dispatcher is an incremental early-route layer, not a full Copilot router rewrite.
- Some detector implementations remain in existing modules/private service helpers to preserve behavior.
- Candidate explanations focus on matched deterministic routes; full negative-candidate tracing is intentionally lightweight.
