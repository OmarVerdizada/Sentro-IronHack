# P2 Professional Conversation Polish Gate Report

## Root Cause Summary

P0 and P1 fixed the highest-risk routing and scoped follow-up failures, but a bad final answer could still escape if a later route or fallback produced text inconsistent with the active scope, operation boundary, language lock, or user correction context.

P2 adds a deterministic final-quality gate so visible answers are checked at the last boundary before being returned to the user.

## Polish Gate Architecture

Added `backend/copilot/conversation_polish.py`.

Core typed objects:

- `AnswerInvariant`
- `AnswerQualityReport`
- `PolishDecision`
- `PolishRepair`
- `ResponseLengthPolicy`
- `FrustrationContext`

The gate is called from `backend/copilot/service.py::handle_chat` after terminal language enforcement and masking. It is offline-only and does not call providers, translators, tools, shell, Git, file, browser, MCP, or code execution.

## Invariant Families

Implemented deterministic checks for:

- `scope_consistency`
- `selected_finding_suppression`
- `task_frame_obligation`
- `operation_boundary`
- `fallback_family_correctness`
- `language_lock`
- `internal_text_leakage`
- `response_length`
- `user_frustration_context`
- `evidence_metric_presence`
- `unsupported_capability_honesty`

The response metadata now carries safe polish fields such as `polish_gate_used`, `polish_passed`, `polish_failed_invariants`, `polish_repair_action`, `polish_scope_violation`, `polish_operation_boundary_checked`, `polish_fallback_family_checked`, `polish_language_repair_applied`, and `polish_user_frustration_detected`.

## Scope Consistency Behavior

The gate reads current explicit severity, active `TaskFrame`, and last count scope. If a scoped detail answer violates the active scope, for example MEDIUM scope returning CRITICAL detail, it suppresses selected-finding context and replaces the unsafe detail with a precise scoped clarification.

Meta/tracking/language complaint routes are excluded from detail-scope blocking so explanatory text is not incorrectly replaced.

## TaskFrame Obligation Behavior

Short continuation turns such as `ver də`, `ver də bəs`, `dedim axı`, and `biri haqqında dedim` are checked against the active task frame. Generic data fallback, internal language fallback, and generic "write a count/list" text are blocked for those turns.

## Operation Boundary Behavior

Scan-operation situations are checked so scan start/capability questions cannot return finding lists. If a finding-list-shaped answer appears for a scan operation, the gate repairs it to the deterministic unsupported scan-start boundary or a scan-action clarification.

P0 scan classification was also tightened for adversarial variants such as:

- `scan səhifəsindən edə bilmirsən?`
- `mən manual etmiyim sən et`

## Fallback Family Fixes

The generic data-missing fallback remains allowed for real missing DSPM data, such as a latest scan summary when no scan exists.

It is blocked for:

- active task-frame continuations;
- scan action/capability requests;
- meta/tracking complaints;
- wrong-route/correction complaints;
- language/internal fallback failures.

## Language and Internal Text Blocking

Under Azerbaijani lock, the gate blocks internal validator text and known Turkish/English leakage such as:

- `Cavab dili qarışmışdı`
- `Cavabda dil qarışığı aşkarlandı`
- `sualı təkrar göndərin`
- `Azerbaijani answer:`
- `Report artifact is ready`
- `Download:`
- `Çok`
- `hazırım`
- `çekinmeyin`

The repair is deterministic through `language_service.enforce_language`; if the result is still unsafe, a short Azerbaijani safe fallback is used without asking the user to resend.

## Frustration Tone Policy

The gate detects correction/frustration terms such as `niyə anlamırsan`, `nə əlaqə`, `dedim axı`, `bəs`, and `ver də`. Metadata records `polish_user_frustration_detected`. Existing P0/P1 recovery answers remain short, specific, and non-cheerful on these turns.

## Response Length Policy

The gate applies compact deterministic budgets:

- social/greeting/status: short response;
- meta/fallback: compact explanation;
- scan operation: short capability boundary;
- evidence-bearing answers preserve evidence lines.

Metadata records `response_length_policy_applied`, `response_length_budget`, and `response_trimmed`.

## Evidence and Metric Gate

For factual DSPM answer families where the route metadata or task type indicates count/list/detail/fix-now/scan-delta behavior, the gate preserves existing metric lines and can append a compact `Skan: ...  Metrik: ...` line when canonical metadata indicates a metric but the visible answer lacks it.

The gate does not fabricate evidence.

## Files Changed

- `backend/copilot/conversation_polish.py`
- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `backend/copilot/situation_guardrails.py`
- `tests/test_p2_conversation_polish_gate.py`
- `tests/test_p2_answer_invariants.py`
- `tests/test_p2_adversarial_phrase_matrix.py`
- `docs/p2_professional_conversation_polish_gate_report.md`

## Tests Added or Updated

Added:

- `tests/test_p2_conversation_polish_gate.py`
- `tests/test_p2_answer_invariants.py`
- `tests/test_p2_adversarial_phrase_matrix.py`

Coverage includes:

- scope violation blocking;
- scan operation boundary;
- generic fallback blocking for meta complaints;
- internal language fallback blocking;
- Turkish leakage repair;
- frustration/correction tone;
- response length policy;
- factual metric preservation;
- adversarial phrase matrix;
- full combined P0/P1/P2 golden transcript.

## Commands Run

- `git status`
- `git branch --show-current`
- `git log --oneline -8`
- `python -m unittest tests.test_p2_answer_invariants tests.test_p2_conversation_polish_gate tests.test_p2_adversarial_phrase_matrix -v`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v`
- `python -m unittest tests.test_route_dispatcher_precedence tests.test_route_dispatcher_metadata tests.test_golden_real_conversations tests.test_golden_transcript_harness tests.test_planner_accuracy_suite -v`
- `python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair tests.test_scan_delta_fix_now_workflows tests.test_conversation_state_v2_topic_switching tests.test_zero_provider_performance_pass tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload tests.test_professional_copilot_followups -v`
- `python -m unittest tests.test_copilot_mvp.CopilotMvpTests.test_no_data_state_returns_exact_fallback -v`
- `python -m unittest discover tests`
- `python -m unittest tests.test_p2_conversation_polish_gate -v`
- `python -m unittest tests.test_p2_answer_invariants -v`
- `python -m unittest tests.test_p2_adversarial_phrase_matrix -v`

## Full Test Result

Fresh full discovery:

```text
python -m unittest discover tests
Ran 829 tests in 103.817s
OK
```

Focused P2 results:

```text
python -m unittest tests.test_p2_conversation_polish_gate -v
Ran 5 tests
OK

python -m unittest tests.test_p2_answer_invariants -v
Ran 3 tests
OK

python -m unittest tests.test_p2_adversarial_phrase_matrix -v
Ran 2 tests
OK
```

## Remaining Limitations

- The gate is deterministic and phrase/rule based; novel leakage patterns may require new rules.
- Scope repair at the final gate uses a precise clarification when it cannot safely re-render a finding detail. Earlier P0/P1 handlers still provide full scoped re-answers for known scoped flows.
- Polish metadata is attached to final response metadata. Existing branch-level audit entries still originate from their route handlers; the audit allowlist has been extended for these fields where route handlers pass them.
- Russian polish behavior was not expanded; P2 focused on Azerbaijani high-risk active routes.
