# P4B Controlled Natural Verbalizer + 3s Fallback Runtime Report

Date: 2026-07-05
Branch: `copilotv2`

## Root Cause

P4A created a safe `ResponseBrainmap` contract, but final wording still came from deterministic renderers. That kept safety and evidence stable, but it did not provide a controlled natural answer layer, timeout behavior, validation, or response variation driven by the brainmap.

## Controlled Verbalizer Architecture

Added `backend/copilot/controlled_verbalizer.py`.

The verbalizer consumes only safe `ResponseBrainmap` fields and the already-rendered safe draft. It does not classify the user turn, choose routes, retrieve evidence, call tools, or decide facts. It either:

- asks the existing local provider to verbalize the brainmap into natural wording;
- returns a local brainmap-based fallback variant on timeout, provider-unhealthy, provider-error, validation failure, or similarity failure;
- leaves structured/evidence renderers intact for non-eligible families.

`service.handle_chat()` now runs:

```text
existing route/render
language enforcement
ResponseBrainmap
controlled verbalizer or structured renderer
P2/P3 polish gate
safe fingerprint persistence
final response
```

## Eligible Brainmap Families

Eligible when the brainmap allows AI verbalization and evidence is not required:

- `SOCIAL`
- `CAPABILITY`
- `ASSISTANT_BEHAVIOR_META`
- `LANGUAGE_AND_OUTPUT_QUALITY`
- `UNSUPPORTED_OR_OUT_OF_SCOPE`
- `AMBIGUOUS_OR_UNKNOWN` when safe and non-evidence

Structured renderers remain primary for:

- `DSPM_FACTUAL`
- `TASK_FRAME`
- `SCAN_OPERATION`
- `MODEL_PROVIDER_STATUS`
- `UTILITY`
- `ARTIFACT`
- `PROFESSIONAL_WORKFLOW`

## 3-Second Timeout / Fallback Behavior

Production timeout default is `3000ms`.

`COPILOT_CONTROLLED_VERBALIZER_TIMEOUT_MS` can lower this in tests. Timeout does not retry repeatedly. The runtime returns a local fallback variant with:

```text
controlled_verbalizer_fallback_used=true
controlled_verbalizer_fallback_reason=timeout
```

## Fallback Variant Strategy

Fallback is generated from brainmap family/subtype/style slots, not from a user-phrase template. Social and assistant-meta fallback variants are selected by family/subtype plus safe session fingerprints.

Examples:

- `SOCIAL.greeting` -> greeting/availability/DSPM next-action variants
- `ASSISTANT_BEHAVIOR_META.response_too_long_feedback` -> short acknowledgement + shorter-answer commitment
- `ASSISTANT_BEHAVIOR_META.repeated_answer_complaint` -> repetition acknowledgement + variation commitment

Fallback obeys `must_not_say`, language lock, selected-finding policy, and length budget.

## Anti-Repetition / Fingerprints

The runtime stores safe hashes, not raw sensitive content:

- `recent_response_fingerprints`
- `recent_brainmap_response_fingerprints`
- `last_response_variant_id`

If verbalized output is too similar for a variation-required brainmap, the runtime makes one quick re-verbalization attempt inside the remaining timeout budget. If still too similar, it uses a fallback variant.

## Style Preference Integration

The verbalizer and fallback read:

- `preferred_verbosity`
- `response_length_budget`
- `max_sentences`
- `max_bullets`
- `user_tone`
- `user_emotion`

For `preferred_verbosity=short`, social/meta answers target one short sentence. Evidence answers are not shortened in a way that drops metrics.

## Validation Rules

Before a verbalized answer is returned, it is validated for:

- language lock;
- no forbidden prefixes;
- no Arabic/Persian script under Azerbaijani lock;
- no malformed/truncated Azerbaijani;
- no `must_not_say` content;
- no selected-finding text when forbidden;
- no generic count/list fallback for assistant-meta turns;
- no invented numbers for non-evidence brainmaps;
- no internal terms such as brainmap, policy, route, provider, prompt, or chain-of-thought;
- response length budget.

Validation failure returns fallback with:

```text
controlled_verbalizer_fallback_reason=validation_failed
```

## Provider Health Behavior

The controlled verbalizer uses existing local provider infrastructure only. It does not add cloud calls or dependencies.

Provider final remains separate:

```text
provider_final_called=false
controlled_verbalizer_called=true|false
```

If the provider-health circuit is open/unhealthy, the verbalizer is skipped and fallback is returned with `provider_unhealthy`. P4B keeps the provider-backed verbalizer behind the explicit local runtime switch `COPILOT_CONTROLLED_VERBALIZER=1`; when it is not enabled, the wrapper records policy metadata and preserves existing deterministic/structured output. This avoids broadening zero-provider behavior during startup and existing regression suites.

## Files Changed

- `backend/copilot/controlled_verbalizer.py`
- `backend/copilot/service.py`
- `backend/copilot/response_brainmap.py`
- `backend/copilot/audit.py`
- `tests/test_p4b_controlled_verbalizer_runtime.py`
- `tests/test_p4b_verbalizer_timeout_fallback.py`
- `tests/test_p4b_natural_variation_policy.py`
- `tests/test_p4b_brainmap_validation.py`
- `docs/p4b_controlled_natural_verbalizer_3s_fallback_report.md`
- `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`

## Tests Added / Updated

Added:

- `tests/test_p4b_controlled_verbalizer_runtime.py`
- `tests/test_p4b_verbalizer_timeout_fallback.py`
- `tests/test_p4b_natural_variation_policy.py`
- `tests/test_p4b_brainmap_validation.py`

Coverage includes social verbalizer calls, no free factual verbalization, timeout fallback, provider-unhealthy fallback, assistant-meta validation, malformed Azerbaijani blocking, fallback variant subtype behavior, provider-final separation, style-short budget, and fingerprint persistence.

## Commands Run

```powershell
python -m compileall backend/copilot
python -m unittest tests.test_p4b_controlled_verbalizer_runtime -v
python -m unittest tests.test_p4b_verbalizer_timeout_fallback -v
python -m unittest tests.test_p4b_natural_variation_policy -v
python -m unittest tests.test_p4b_brainmap_validation -v
python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v
python -m unittest tests.test_p3_fast_situation_arbiter tests.test_p3_capability_typo_no_think tests.test_p3_script_truncation_polish -v
python -m unittest tests.test_p2_conversation_polish_gate tests.test_p2_answer_invariants tests.test_p2_adversarial_phrase_matrix -v
python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation -v
python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v
python -m unittest tests.test_provider_health_circuit_breaker tests.test_model_status_route tests.test_compliment_fastpath_model_down -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_zero_provider_small_talk -v
python -m unittest discover tests
```

## Full Test Result

Latest full discovery:

```text
python -m unittest discover tests
Ran 880 tests in 140.020s
OK
```

## Remaining Limitations

- The provider-backed natural verbalizer is active when explicitly enabled with `COPILOT_CONTROLLED_VERBALIZER=1`; otherwise the P4B wrapper records metadata and preserves existing deterministic output.
- The fallback variant pools are intentionally small and slot-based; P4C/P4D can expand natural style breadth.
- Audit entries created before the final wrapper do not get a second audit write for the controlled verbalizer; response metadata and session fingerprints do reflect P4B runtime decisions.
