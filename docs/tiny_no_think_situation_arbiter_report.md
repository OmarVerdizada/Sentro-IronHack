# Tiny No-Think Situation Arbiter Report

Date: 2026-07-04

## What changed

Added `backend/copilot/situation_arbiter.py`, a classifier-only arbiter for ambiguous or low-confidence Situation Intelligence decisions. It consumes the existing `SituationDecision`, `SituationCandidate`, and `situation_policy.py` registry contracts and returns a validated classification result.

The arbiter does not answer the user, execute tools, inspect scan data, create reports, or decide DSPM facts.

## Classifier-only design

The arbiter prompt is constrained to JSON classification. It includes:

- allowed situation ids from the policy registry;
- compact policy summaries;
- deterministic candidate summaries;
- safe context flags only;
- target language;
- schema instructions;
- explicit instructions not to answer the user or invent scan/finding/report facts.

It excludes raw findings, raw secrets, scan JSON, artifact contents, long previous answers, conversation history, system prompts, and implementation secrets.

## Runtime integration

Runtime integration is additive and conservative. `service.py` still lets RouteDispatcher, repair handlers, professional follow-ups, contract routes, and canned deterministic routes run first.

The arbiter may run only just before `plan_request`, and only when all of these are true:

- deterministic Situation Intelligence says the decision is unknown/low-confidence enough for arbiter use;
- RouteDispatcher produced no decision;
- contract routing is still `legacy`;
- heuristic task type is `general`;
- planner is not already required;
- there is no selected finding, shown list, count scope, artifact scope, or previous answer context;
- the message looks like ambiguous analysis wording.

This preserves existing deterministic and planner-backed behaviors while giving future 8D/8E work a safe low-confidence bridge.

## When it runs

The standalone arbiter API supports unknown/low-confidence/conflict cases such as:

- `unknown.low_confidence`;
- `unknown.needs_ai_arbiter`;
- `unknown.unclear_pronoun`;
- `unknown.multi_intent`;
- `unknown.needs_clarification`.

Runtime use is narrower for this prompt: context-free, generic, ambiguous-analysis messages only.

## When it is blocked

The service gate blocks arbiter runtime use for high-confidence or existing-route situations, including:

- safety boundary requests;
- raw secret/private value requests;
- prompt injection or arbitrary tool requests;
- language and malformed-output complaints;
- artifact UX routes;
- DSPM count/list/factual routes;
- selected-finding or shown-list follow-ups;
- scan delta/fix-now;
- social/capability/simple arithmetic routes;
- existing contract/planner/follow-up routes.

## Schema and validation

`SituationArbiterResult` validates:

- `situation_id` exists in the registry and request allow-list;
- confidence is between 0 and 1;
- response mode is a known `ResponseMode`;
- booleans are actual booleans;
- `safety_flags` is a string list;
- `reason_short` and `clarification_question` are short and secret-safe;
- unexpected fields such as `final_answer` reject the payload;
- policy wins over model output for provider allowance.

Invalid JSON, timeout, unknown ids, and validation errors fall back to `unknown.needs_clarification`.

## Fallback behavior

Failures return a deterministic local clarification. They do not call provider final answer or translator.

For safe-refusal policies, runtime returns a local safe-refusal string. For other arbiter classifications in this prompt, runtime returns a local clarification rather than executing routes.

## Metadata

Safe additive metadata fields:

- `situation_arbiter_used`
- `situation_arbiter_timed_out`
- `situation_arbiter_invalid_json`
- `situation_arbiter_provider_error`
- `situation_arbiter_situation_id`
- `situation_arbiter_confidence`
- `situation_arbiter_reason`
- `situation_arbiter_safety_flags`
- `situation_arbiter_latency_ms`
- `situation_final_source`

No raw JSON, raw user text, secrets, findings, artifact contents, or previous answer text are exposed in metadata.

## Provider budget impact

No dependencies, cloud APIs, or new providers were added. The default provider call uses the existing local `call_ollama` path with JSON mode, no-think instructions, temperature 0, `num_predict` 180, and a 2000 ms wrapper timeout. Existing deterministic zero-provider routes are blocked from arbiter use.

Tests use injectable fake provider calls and never call real Ollama.

## Tests added

- `tests/test_situation_arbiter_core.py`
- `tests/test_situation_arbiter_validation.py`
- `tests/test_situation_arbiter_integration.py`

## Commands run

- `git status`
- `git branch --show-current`
- `git log --oneline -10`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_situation_arbiter_core -v`
- `python -m unittest tests.test_situation_arbiter_validation -v`
- `python -m unittest tests.test_situation_arbiter_integration -v`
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

## Full test result

Final full discovery result:

`Ran 746 tests in 67.811s - OK`

All targeted 8D, 8C, 8B, RouteDispatcher, golden transcript, planner accuracy, Prompt 18, canonical answer, zero-provider, language, scan-delta/fix-now, ConversationState v2, and professional follow-up suites passed.

## Remaining limitations

- Runtime use is deliberately narrower than the standalone arbiter API to avoid taking over legacy planner/contract behavior.
- The arbiter does not execute any newly classified route; it only produces safe metadata and local clarification/refusal.
- Future prompts can widen runtime use after adding more golden tests around ambiguity and clarification.

## Next recommended prompt

Prompt 8E: add the fast AI verbalizer for policy-approved `FAST_VERBALIZER` situations, keeping provider use tiny, local, non-factual, and separate from the arbiter.
