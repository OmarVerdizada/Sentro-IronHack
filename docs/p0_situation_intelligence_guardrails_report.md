# P0 Situation Intelligence Guardrails Report

## Root Cause Summary

The remaining trust failures came from route and context precedence gaps:

- scan/action language could fall through to finding-list routes;
- detail follow-ups could inherit stale selected findings instead of the latest count scope;
- user complaints about conversation tracking or wrong scope could fall into generic DSPM data fallback;
- internal language validator failures could surface implementation text to the user;
- Azerbaijani-locked responses still allowed small Turkish leakage;
- repeated greetings were deterministic but too static.

## New P0 Guardrail Layer

Added `backend/copilot/situation_guardrails.py` as a small deterministic layer before provider fallback and selected-finding resolution. It returns typed `P0SituationDecision` metadata for high-risk situations:

- `scan_start_request`
- `scan_action_capability_question`
- `incomplete_scan_action_request`
- `count_scope_detail_followup`
- `scope_correction`
- `conversation_tracking_complaint`
- `wrong_route_recovery`
- `capability_question_typo`

The dispatcher now gives P0 guardrails priority `98`, directly below malformed-output complaints and above normal language/conversation/finding routes. P0 routes are rendered locally with `situation_provider_mode=NO_PROVIDER` and `situation_zero_provider=True`.

## Scope Arbiter Rules

Added `resolve_context_scope(...)` to enforce:

1. current explicit user scope;
2. current correction scope;
3. last count scope;
4. last shown list;
5. selected finding;
6. none.

The arbiter suppresses selected findings when a current severity or last count scope is available. LOW count follow-ups now use LOW scope and never stale CRITICAL selected context.

## Scan/Action Capability Boundary

Scan operation messages are classified before finding routes. Chat scan start is treated as unsupported because no safe existing Copilot chat scan-start operation is exposed.

Supported deterministic responses:

- scan start/capability request: explains chat cannot currently start a scan and directs users to File Server Scan;
- incomplete scan action: asks whether the user wants a new scan or latest scan result.

No shell, Git, browser, MCP, file, code-execution, or new runtime tool exposure was added.

## Recovery Controller Behavior

Wrong-scope and tracking complaints now use deterministic recovery:

- detects correction or complaint;
- resolves the corrected scope;
- re-answers immediately when scope data is available;
- otherwise returns a short meta explanation instead of generic DSPM data fallback.

LOW correction complaints now acknowledge the scope mistake and return LOW-scoped findings/details.

## Language Finalization Fixes

`language_service` now repairs/blocklists common Turkish leakage under Azerbaijani lock:

- `Çok/çok` -> `Çox/çox`
- `iyidir` -> `yaxşıdır`
- `hazırım` -> `hazıram`
- `çekinmeyin` -> `çəkinməyin`

The internal mixed-language fallback no longer asks the user to resend and no longer exposes `Cavabda dil qarışığı aşkarlandı...`.

## Fallback Family Split

P0 metadata now distinguishes:

- `unsupported_operation`
- `ambiguous_action_clarification`
- `meta_tracking_explanation`
- `wrong_scope_recovery`
- `language_repair_fallback`
- `safe_out_of_scope`

The generic DSPM data-missing fallback is not used for scan action, tracking complaints, or wrong-route recovery.

## Repeated Greeting Behavior

Greeting remains no-provider and deterministic, but uses local variants tracked with:

- `social_repetition_count`
- `response_variant_id`

All Azerbaijani variants still include `Salam` for legacy fast-path compatibility.

## Files Changed

- `backend/copilot/situation_guardrails.py`
- `backend/copilot/route_dispatcher.py`
- `backend/copilot/service.py`
- `backend/copilot/language_service.py`
- `backend/copilot/situation_classifier.py`
- `backend/copilot/audit.py`
- `tests/test_p0_situation_intelligence_guardrails.py`
- `tests/test_p0_scope_recovery.py`
- `tests/test_p0_scan_action_boundary.py`
- `docs/p0_situation_intelligence_guardrails_report.md`

## Tests Added

- `tests/test_p0_situation_intelligence_guardrails.py`
- `tests/test_p0_scope_recovery.py`
- `tests/test_p0_scan_action_boundary.py`

## Commands Run

```bash
git status
git branch --show-current
git log --oneline -8
python -m compileall backend/copilot
python -m unittest tests.test_p0_situation_intelligence_guardrails -v
python -m unittest tests.test_p0_scope_recovery -v
python -m unittest tests.test_p0_scan_action_boundary -v
python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v
python -m unittest tests.test_route_dispatcher_precedence tests.test_route_dispatcher_metadata -v
python -m unittest tests.test_golden_real_conversations tests.test_golden_transcript_harness -v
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

Final full discovery:

```text
Ran 809 tests in 85.348s

OK
```

Focused P0 suite:

```text
Ran 11 tests in 3.479s

OK
```

## Remaining Limitations

- Chat still cannot start scans because no safe existing Copilot chat scan-start capability is exposed.
- Scope detail recovery is severity-based for P0; richer artifact/object arbitration can be added later without changing provider policy.
- P0 operation classification is deterministic and pattern-based by design; no AI arbiter was added for this pass.
