# P4A Response Brainmap Contract Report

Date: 2026-07-05
Branch: `copilotv2`

## Root cause

The Copilot had strong deterministic renderers and final polish gates, but no universal typed object saying what the response should mean, what evidence/policy applies, and what must not be said before final rendering. Meta/style turns could still reach provider fallback when no deterministic route matched, and existing response metadata was route-specific instead of universal.

## ResponseBrainmap contract

Added `backend/copilot/response_brainmap.py` with typed dataclasses:

- `ResponseBrainmap`
- `BrainmapSituation`
- `BrainmapPolicy`
- `BrainmapContent`
- `BrainmapEvidence`
- `BrainmapStyle`
- `BrainmapSafety`
- `BrainmapFallback`
- `BrainmapContext`
- `BrainmapRenderPlan`

The contract is safe to store: it exposes only route/task names, policy flags, metric names, scan/source IDs, confidence, style settings, and fallback timing. It does not store raw secrets, raw file contents, hidden prompts, chain-of-thought, provider stack traces, or raw sensitive evidence values.

## Universal situation families

P4A maps current major routes into the requested families:

`SOCIAL`, `CAPABILITY`, `ASSISTANT_BEHAVIOR_META`, `MODEL_PROVIDER_STATUS`, `DSPM_FACTUAL`, `TASK_FRAME`, `SCAN_OPERATION`, `ARTIFACT`, `PROFESSIONAL_WORKFLOW`, `LANGUAGE_AND_OUTPUT_QUALITY`, `UTILITY`, `UNSUPPORTED_OR_OUT_OF_SCOPE`, and `AMBIGUOUS_OR_UNKNOWN`.

Existing renderers continue to produce final text, but `handle_chat` now attaches a brainmap to every visible answer that passes the final wrapper. Assistant-behavior meta turns that previously fell to provider fallback now use the brainmap policy to return a local deterministic P4A answer.

## Response policy runtime

Added helpers:

- `build_response_brainmap(...)`
- `ensure_response_brainmap(...)`
- `apply_brainmap_policy(...)`
- `brainmap_to_metadata(...)`
- `deterministic_policy_answer(...)`

Response metadata now includes safe `brainmap_*` fields such as family, subtype, provider policy, evidence policy, fallback timing, variation, and selected-finding/previous-answer permissions.

## Provider policy

For P4A, provider final is represented and denied for social, capability, assistant-behavior meta, model/provider status, task-frame, scan-operation, language-quality, utility, unsupported/out-of-scope, DSPM factual, professional workflow, and artifact routes.

Unknown/general questions preserve current provider behavior through `AMBIGUOUS_OR_UNKNOWN` with `brainmap_provider_final_allowed` reflecting the current policy. This does not broaden provider use.

Neutral model-status wording such as `model işləyir?` now routes to the stored provider-health snapshot and does not call the provider.

## 3-second fallback policy field

Every brainmap includes:

```text
fallback_after_ms=3000
```

and a safe fallback plan with family, variant family, must-say summary, and must-not-say summary. P4A does not implement the future async natural verbalizer timeout.

## Style and variation fields

Brainmaps include:

- `variation_required`
- `avoid_repeating_last_n`
- `preferred_verbosity`
- `response_length_budget`
- `expected_answer_shape`

Repeated greetings and repeated-answer complaints set variation policy, including `avoid_repeating_last_n=3` where applicable.

## Integration points

Changed:

- `backend/copilot/service.py` - final `ensure_response_brainmap` attachment and assistant-meta provider-deny checkpoint.
- `backend/copilot/provider_health.py` - neutral `model işləyir?` status detection from stored health.
- `backend/copilot/audit.py` - safe `brainmap_*` audit allowlist.

Added:

- `backend/copilot/response_brainmap.py`

## Tests added

- `tests/test_p4a_response_brainmap_contract.py`
- `tests/test_p4a_brainmap_route_coverage.py`
- `tests/test_p4a_brainmap_provider_policy.py`

## Commands run

```powershell
git status
git branch --show-current
git log --oneline -8
python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v
python -m compileall backend/copilot
python -m unittest tests.test_p3_fast_situation_arbiter tests.test_p3_capability_typo_no_think tests.test_p3_script_truncation_polish -v
python -m unittest tests.test_p2_conversation_polish_gate tests.test_p2_answer_invariants tests.test_p2_adversarial_phrase_matrix -v
python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation -v
python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v
python -m unittest tests.test_provider_health_circuit_breaker tests.test_model_status_route tests.test_compliment_fastpath_model_down -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_zero_provider_small_talk -v
```

## Full test result

Final full discovery:

```text
python -m unittest discover tests
Ran 870 tests in 120.435s
OK
```

Focused P4A suite:

```text
python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v
Ran 7 tests
OK
```

## Remaining limitations

- P4A uses deterministic policy answers for newly blocked assistant-meta fallback cases; the controlled natural AI verbalizer is deferred to P4B.
- The brainmap controls policy and metadata for all final responses, but not every older renderer consumes the full `must_say` structure internally yet.
- Brainmap classification is intentionally conservative and local-only; future P4B/P4C work can add controlled verbalization and richer arbitration without changing the metadata contract.
