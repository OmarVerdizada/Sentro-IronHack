# P1 Scoped Task Frame Controller Report

## Root cause summary

P0 added deterministic guardrails for the highest-risk failures, but scoped follow-ups still depended on legacy context fragments such as last count scope, last shown list, and selected finding. Short continuation messages could therefore be resolved by stale selected-finding state instead of the user's active scoped task.

The failing P1 transcript showed the missing model clearly: after a MEDIUM alert count, "random biri haqqında məlumat ver", "biri haqqında dedim", explicit correction text, and "ver də bəs" all needed to carry one active task frame forward.

## TaskFrame model

Added `backend/copilot/task_frame_controller.py` with compact typed dataclasses:

- `TaskFrameScope`
- `TaskFrameAction`
- `TaskFrameSelectionPolicy`
- `TaskFrame`
- `PendingUserIntent`
- `TaskFrameResolution`

`ConversationState` now persists a sanitized `active_task_frame` in both the legacy session context and `conversation_state_v2`. The frame stores only safe compact metadata: scope values, object alias, metric name, scan id, selection policy, pending state, forbidden context sources, and safe selected item ids/names.

## Frame creation and update rules

Scoped count routes create a count frame:

- `user_goal=scoped_count`
- `action=count`
- `scope_kind=severity`
- `scope_values`, for example `["MEDIUM"]`
- `object_alias=alert_as_finding` when the route has normalized alert to file-level finding
- `metric_name=file_level_finding_count`

Scoped one-item detail requests create or update a detail frame when the wording asks for one/random/representative item from a scoped set. Explicit filename, numbered item, and "last critical alert" requests are left to the existing selected-item/detail resolver.

## Short follow-up resolution

The resolver handles short continuation phrases such as:

- `biri haqqında dedim`
- `ver də`
- `ver də bəs`
- `haqqında məlumat ver`
- `hə onu ver`
- `başqa biri ver`

Resolution priority is:

1. current explicit correction scope
2. active pending or last scoped `TaskFrame`
3. last count scope
4. legacy selected/list routes only when the frame does not own the turn

Task-frame answers include audit metadata such as `task_frame_controller_used`, `task_frame_action`, `task_frame_scope_values`, `short_followup_resolved`, and `answer_obligation_used`.

## Correction recovery

Explicit scoped complaints such as `bir medium alert haqqında məlumat ver dedim sən niyə anlamırsan??` create a correction frame with `user_goal=wrong_scope_recovery` and immediately answer from the corrected scope. The response acknowledges the scope mismatch and opens one matching scoped finding instead of returning a generic apology.

## Answer obligation behavior

When an active frame already represents a pending scoped detail/correction task, continuation turns fulfill that frame. They do not fall through to language-validator fallback, DSPM data-missing fallback, or generic "write a count/list/comparison question" text.

## Selected-finding rejection policy

The frame resolver suppresses stale selected findings when they are outside the active severity scope. A CRITICAL selected finding cannot win over an active MEDIUM or LOW frame on scoped continuation/correction turns. Metadata records `route_rejected`, `rejected_route_id`, and `rejection_reason` when suppression applies.

## Random and representative selection policy

`random biri` uses deterministic pseudo-random selection from the scoped set. The seed is based on conversation id, scan id, scope values, and frame id, making it stable inside the frame and testable.

Non-random one-item requests use a representative policy:

1. highest risk score
2. severity priority
3. stable id/name tie-breaker

`başqa biri` selects a different scoped item when available; otherwise it says no other item exists in that scope.

## Fallback and language protection

P1 continuation turns are zero-provider deterministic routes. They do not expose internal language-validator fallback text and do not use the generic DSPM data-missing fallback for scoped task continuations.

## Files changed

- `backend/copilot/task_frame_controller.py`
- `backend/copilot/conversation_state.py`
- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `tests/test_p1_task_frame_controller.py`
- `tests/test_p1_scoped_followup_resolution.py`
- `tests/test_p1_correction_answer_obligation.py`
- `docs/p1_scoped_task_frame_controller_report.md`

## Tests added or updated

Added P1 regression coverage for:

- scoped task frame creation from MEDIUM alert count
- random one-item detail from scoped MEDIUM frame
- short follow-up fulfillment
- explicit correction recovery
- answer obligation for `ver də bəs`
- LOW count/detail preservation
- stale selected-finding rejection
- `başqa biri` selection
- zero-item scoped detail
- full golden failing transcript

## Commands run

- `git status`
- `git branch --show-current`
- `git log --oneline -8`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_p1_task_frame_controller -v`
- `python -m unittest tests.test_p1_scoped_followup_resolution -v`
- `python -m unittest tests.test_p1_correction_answer_obligation -v`
- `python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation -v`
- `python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v`
- `python -m unittest tests.test_route_dispatcher_precedence tests.test_route_dispatcher_metadata -v`
- `python -m unittest tests.test_golden_real_conversations tests.test_golden_transcript_harness -v`
- `python -m unittest tests.test_planner_accuracy_suite -v`
- `python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair -v`
- `python -m unittest tests.test_scan_delta_fix_now_workflows -v`
- `python -m unittest tests.test_conversation_state_v2_topic_switching -v`
- `python -m unittest tests.test_zero_provider_performance_pass -v`
- `python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v`
- `python -m unittest tests.test_professional_copilot_followups -v`
- `python -m unittest tests.test_copilot_mvp.CopilotMvpTests.test_filename_details_request_resolves_explicit_file_not_list tests.test_copilot_mvp.CopilotMvpTests.test_wide_information_about_last_critical_alert_resolves_item_five tests.test_copilot_mvp.CopilotMvpTests.test_exact_failed_conversation_routes_each_task_correctly tests.test_copilot_mvp.CopilotMvpTests.test_plan_fixup_override_is_logged_without_raw_secret tests.test_copilot_mvp.CopilotMvpTests.test_direct_detail_sets_current_item_for_remediation_followup -v`
- `python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v`
- `python -m unittest discover tests`

## Full test result

Fresh final verification:

- `python -m compileall backend/copilot` passed.
- `python -m unittest discover tests` passed: 819 tests run, 0 failures, 0 errors.

Focused P1/P0 verification:

- `python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v` passed: 21 tests run, 0 failures, 0 errors.

## Remaining limitations

- Task frames currently cover severity-scoped finding/alert flows. Other scope kinds listed in the model are reserved for future deterministic expansion.
- Random selection is stable within the frame by design; it is not meant to be globally random.
- The resolver intentionally avoids explicit filename, numbered, and "last alert" routes so existing item-detail behavior remains authoritative for those requests.
