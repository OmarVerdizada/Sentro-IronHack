# Fast AI Verbalizer Layer Report

Date: 2026-07-05
Branch: `copilotv2`

## What Was Added

Added `backend/copilot/verbalizer.py`, a tiny local verbalizer for policy-approved safe drafts.

It defines:

- `VerbalizerRequest`
- `VerbalizerResult`
- `is_verbalizer_enabled`
- `is_verbalizer_eligible`
- `build_verbalizer_prompt`
- `validate_verbalizer_output`
- `fallback_verbalization`
- `run_fast_verbalizer`

The verbalizer receives only a prepared `safe_draft` and safe policy metadata. It does not receive raw user history, scan JSON, finding details, secret values, artifact file contents, artifact URLs, or system/developer prompts.

## What It Is Not

The verbalizer is not a planner, arbiter, data source, factual renderer, language repair path, report creator, artifact-link generator, or safety-refusal generator.

It cannot invent counts, scan ids, findings, report status, artifact links, owners, evidence, or completed actions. Provider output is discarded if it adds those.

## Eligible Situations

The core module enforces `SituationDecision` / policy registry checks:

- `response_mode == FAST_VERBALIZER`
- `provider_mode == TINY_NO_THINK_VERBALIZER`
- `verbalizer_allowed == true`
- no required evidence or canonical answer
- safe draft exists and passes secret/fact safety checks
- family is an allowed non-factual family

Runtime integration is narrower: only `social.praise` and `social.thanks` pass through the verbalizer helper from the canned-response branch.

## Forbidden Situations

The verbalizer is not run for:

- any `dspm.*` factual route
- scan delta or fix-now
- selected finding or aggregate remediation
- artifact create/link/download/status
- language complaints or malformed-output repair
- safety refusals and raw secret/private-value requests
- arbitrary shell/Git/file/browser/MCP/code-execution requests
- count, scope, shown-list, previous-answer factual rerenders

## Feature Gate

Provider verbalization is disabled by default.

Set `COPILOT_FAST_VERBALIZER=1` to enable the local provider call. Tests can also inject a fake provider into `run_fast_verbalizer`.

When disabled, `run_fast_verbalizer` returns deterministic local fallback wording and performs no provider call. Existing zero-provider factual and small-talk routes remain zero-provider unless the feature gate is explicitly enabled for the narrow social branch.

## Prompt Design

The prompt uses `/no_think` and includes only:

- target language
- max words
- situation id
- response/provider mode
- style hint
- safe draft

It explicitly forbids added facts, scan/count/finding/file/report/link/tool/provider/action mentions unless already in the draft, reasoning, JSON, and language prefixes such as `Azerbaijani answer:` or `Azərbaycanca cavab:`.

## Validation Rules

Provider output is validated before final use:

- reject empty output
- reject forbidden answer prefixes
- reject over-length output
- reject target-language failure through `language_service.validate_mixed_language`
- reject secret-like values
- reject new URLs, filenames, or numbers
- reject scan/report/finding/file/link/count/tool/provider mentions not in the safe draft
- reject unsupported action claims such as created, downloaded, fixed, rotated, checked scan, or generated report
- clean boilerplate, apply sensitive masking, and enforce final language after validation

Invalid output falls back immediately to deterministic wording.

## Fallback Behavior

Fallback uses tiny local micro-template pools for `social.praise` and `social.thanks` in Azerbaijani and English.

Selection is deterministic, based on `conversation_id` when present, otherwise a stable hash of `situation_id + safe_draft`. There is no randomness, so tests remain stable.

Clarification fallback uses the safe draft directly.

## Runtime Integration

`backend/copilot/service.py` integrates the verbalizer only after `get_canned_response` has produced a safe local draft for `social.praise` or `social.thanks`.

Factual, artifact, safety, language-repair, planner, workflow, RouteDispatcher, and canonical-renderer branches do not call the verbalizer.

## Metadata

Safe metadata fields added:

- `fast_verbalizer_enabled`
- `fast_verbalizer_eligible`
- `fast_verbalizer_used`
- `fast_verbalizer_timed_out`
- `fast_verbalizer_validation_failed`
- `fast_verbalizer_fallback_used`
- `fast_verbalizer_latency_ms`
- `fast_verbalizer_situation_id`
- `fast_verbalizer_provider_mode`
- `fast_verbalizer_reason`
- `verbalizer_call_count`
- `arbiter_call_count`
- `planner_call_count`
- `final_provider_call_count`

Metadata excludes prompt text, raw provider output, raw user text, secrets, findings, scan data, URLs, and artifact ids.

## Provider Budget Impact

No cloud APIs, new providers, external calls, or dependencies were added.

When enabled and valid, the verbalizer uses the existing local `call_ollama` path with no-think chat settings, low temperature, short token budget, and a 1500 ms wrapper timeout. Planner and final-answer provider flags remain false for verbalizer turns. Role-specific call counts distinguish verbalizer budget from planner, final-answer, arbiter, and translator budget.

## Tests Added

- `tests/test_fast_verbalizer_core.py`
- `tests/test_fast_verbalizer_validation.py`
- `tests/test_fast_verbalizer_integration.py`

Coverage includes eligibility, blocked factual/artifact/safety situations, prompt sanitization, fake provider success, timeout fallback, invalid language fallback, added-fact rejection, forbidden-prefix rejection, length rejection, disabled-by-default fallback, enabled social praise integration, thanks fallback, and factual routes not calling the verbalizer.

## Commands Run

Initial red tests:

```powershell
python -m unittest tests.test_fast_verbalizer_core -v
python -m unittest tests.test_fast_verbalizer_validation -v
python -m unittest tests.test_fast_verbalizer_integration -v
```

Targeted green tests so far:

```powershell
python -m compileall backend/copilot
python -m unittest tests.test_fast_verbalizer_core -v
python -m unittest tests.test_fast_verbalizer_validation -v
python -m unittest tests.test_fast_verbalizer_integration -v
python -m unittest tests.test_zero_provider_small_talk -v
python -m unittest tests.test_situation_arbiter_core -v
python -m unittest tests.test_situation_arbiter_validation -v
python -m unittest tests.test_situation_arbiter_integration -v
python -m unittest tests.test_situation_classifier_core -v
python -m unittest tests.test_situation_classifier_precedence -v
python -m unittest tests.test_situation_classifier_dispatcher_integration -v
python -m unittest tests.test_situation_policy_registry -v
python -m unittest tests.test_situation_decision_contract -v
python -m unittest tests.test_route_dispatcher_situation_bridge -v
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

- `python -m compileall backend/copilot`: passed.
- `tests.test_fast_verbalizer_core`: `Ran 7 tests ... OK`.
- `tests.test_fast_verbalizer_validation`: `Ran 6 tests ... OK`.
- `tests.test_fast_verbalizer_integration`: `Ran 4 tests ... OK`.
- `tests.test_situation_arbiter_core`: `Ran 3 tests ... OK`.
- `tests.test_situation_arbiter_validation`: `Ran 5 tests ... OK`.
- `tests.test_situation_arbiter_integration`: `Ran 5 tests ... OK`.
- `tests.test_situation_classifier_core`: `Ran 15 tests ... OK`.
- `tests.test_situation_classifier_precedence`: `Ran 5 tests ... OK`.
- `tests.test_situation_classifier_dispatcher_integration`: `Ran 3 tests ... OK`.
- `tests.test_situation_policy_registry`: `Ran 9 tests ... OK`.
- `tests.test_situation_decision_contract`: `Ran 4 tests ... OK`.
- `tests.test_route_dispatcher_situation_bridge`: `Ran 1 test ... OK`.
- `tests.test_route_dispatcher_precedence`: `Ran 9 tests ... OK`.
- `tests.test_route_dispatcher_metadata`: `Ran 3 tests ... OK`.
- `tests.test_golden_real_conversations`: `Ran 6 tests ... OK`.
- `tests.test_golden_transcript_harness`: `Ran 1 test ... OK`.
- `tests.test_planner_accuracy_suite`: `Ran 5 tests ... OK`.
- language package + mixed Azerbaijani repair: `Ran 10 tests ... OK`.
- scan delta/fix-now workflows: `Ran 9 tests ... OK`.
- ConversationState v2 topic switching: `Ran 9 tests ... OK`.
- zero-provider performance pass: `Ran 5 tests ... OK`.
- canonical answer/metric/session payload group: `Ran 7 tests ... OK`.
- professional follow-ups: `Ran 12 tests ... OK`.
- zero-provider small-talk: `Ran 2 tests ... OK`.

Full discovery:

```text
python -m unittest discover tests
Ran 763 tests in 72.573s
OK
```

## Remaining Limitations

- Runtime use is intentionally limited to `social.praise` and `social.thanks`.
- Educational/general/complaint/clarification verbalization remains core-capable but not broadly wired into service.
- The no-fact-addition validator is deterministic and conservative; safe provider outputs can be rejected if they introduce numbers, filenames, URLs, action claims, or factual route terms.
- Real Ollama behavior was not tested; provider tests use injected fakes.

## Next Recommended Prompt

Prompt 8F: expand golden Situation Intelligence coverage for verbalizer budgets, unknown clarification behavior, and provider-role metadata across multi-turn transcripts.
