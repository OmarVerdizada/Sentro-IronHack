# P3 — Fast Situation Arbiter + No-Think Capability Polish

Branch: `copilotv2` (main untouched, no push). Backend-only, local-only. No new
dependencies, no cloud/external APIs, no runtime tools exposed. Zero-provider
throughout — no new model call was added.

## Root cause of the failing transcript

`nəələr edəbilirsən` normalises (accent-fold) to `neeler edebilirsen`. The double
`ee` (from `əə`) broke every capability regex in
`situation_guardrails.is_capability_typo_question`, so the message missed the
existing zero-provider `capability_question_typo` route and fell through to slow
provider fallback. The provider then emitted the broken answer seen in the
transcript: Arabic/Persian script (`حساس`), Turkish/English-mixed terms
(`Scan summaryları`, `Remediasyon`, `Expose olunmuş`, `priotizasiya`), and a
truncated final sentence (`… bir şey istəy`).

Two gaps: (1) typo-heavy capability questions weren't recognised; (2) nothing
scrubbed foreign script / mixed terms / truncation from a final answer that did
slip through to the provider.

## What was added

### Part A — Fast Situation Arbiter (`backend/copilot/fast_situation_arbiter.py`, new)

Typed, pure, zero-provider mechanism:

- `FastSituationDecision` (situation_id, confidence, reason, signals,
  response_mode, speed_budget_ms, provider/planner/translator/selected-finding
  allowances, uses_dspm_data, metadata) with `to_metadata()`.
- Response modes: `NO_MODEL_STATIC_RENDERER`, `NO_MODEL_VARIANT_RENDERER`,
  `FAST_VERBALIZER_ALLOWED`, `CLARIFY_SHORT`, `ESCALATE_STRUCTURED_PLANNER`.
- `classify_fast_situation()` covers capability_question_typo, greeting,
  status_check, thanks, praise, and `unknown_short_input` (short lightweight
  input → provider blocked). All returned decisions are `provider_allowed=False`.

No new slow model call is introduced. True no-think AI verbalizer remains future
work; P3 uses the existing deterministic capability renderer.

### Part B — Robust capability typo normalization

`normalize_fast_text()` = accent-fold + `collapse_repeats()` (collapses any run
of a repeated character to one). `is_capability_question()` then matches merged /
diacritic / typo variants. All 16 required variants route to capability; scan /
file-server action questions are deferred (they must get the boundary answer),
and 1st-person remediation/advice (`nələr edəbilərəm`, `nə məsləhət görürsən`) is
excluded by requiring **2nd-person** verb forms. Normalization is detection-only;
evidence, filenames, scan IDs and URLs are never rewritten.
`situation_guardrails.is_capability_typo_question` now delegates to this matcher,
so the existing zero-provider `capability_question_typo` P0 route fires for all
variants (the end-to-end fix).

### Part C — Capability answer quality

The existing `capability_registry.render_capabilities("az")` is already short (6
bullets + honesty section), clean Azerbaijani, and honest (it does not claim to
start scans). It is reused verbatim as the deterministic capability answer.

### Parts D/E/G — Polish gate guards (`backend/copilot/conversation_polish.py`)

`validate_final_answer` now, for Azerbaijani non-evidence prose:

- **D — foreign script**: blocks Arabic/Persian ranges (U+0600–06FF, 0750–077F,
  08A0–08FF) unless the user themselves used that script; deterministic repair,
  else clean replacement. Metadata `script_contamination_blocked`,
  `script_contamination_ranges`.
- **E — truncation**: detects dangling connectors (`və`, `ilə`, `üçün`, `ki`, …)
  and incomplete stems (`istəy`, `edə`, `verə`, `varsa`); drops the unfinished
  trailing sentence (preserving bullets) or falls back. Metadata
  `truncation_detected`, `truncation_repair_applied`.
- **G — mixed terms**: `Scan summaryları`, `Kəritik`, `Remediasyon`,
  `Expose olunmuş`, `priotizasiya`, `Həساس`, `حساس`, `çəkinmeyin`, … are repaired
  or, for capability/social answers, replaced with the clean local capability
  answer. No provider is called.

Evidence answers (counts / findings / lists / canonical) are exempt so real DSPM
evidence is never clobbered.

### Part F — No slow fallback for short lightweight inputs

Capability typos → zero-provider P0. Greeting / status / thanks / praise already
have zero-provider canned families (verified). The arbiter flags remaining short
casual/meta inputs with `lightweight_input_provider_blocked`.

### Part H — Audit metadata

`fast_situation_arbiter_used`, `fast_situation_id`, `fast_situation_confidence`,
`fast_response_mode`, `speed_budget_ms`, `provider_suppressed_for_fast_situation`,
`capability_typo_normalized`, `script_contamination_blocked`,
`script_contamination_ranges`, `truncation_detected`, `truncation_repair_applied`,
`lightweight_input_provider_blocked`. No raw secrets logged.

## Files changed

- `backend/copilot/fast_situation_arbiter.py` — new module (arbiter + guards).
- `backend/copilot/situation_guardrails.py` — delegate capability typo detection;
  add capability audit flags.
- `backend/copilot/conversation_polish.py` — script/mixed-term/truncation guards,
  helpers, metadata.
- `tests/test_p3_fast_situation_arbiter.py`,
  `tests/test_p3_capability_typo_no_think.py`,
  `tests/test_p3_script_truncation_polish.py` — new (19 tests).

## Tests / commands run

- `python -m compileall backend/copilot` → OK
- `python -m unittest tests.test_p3_fast_situation_arbiter tests.test_p3_capability_typo_no_think tests.test_p3_script_truncation_polish` → OK (19)
- P0/P1/P2 suites (`test_p0_*`, `test_p1_*`, `test_p2_*`) → OK
- `test_route_dispatcher_precedence`, `test_route_dispatcher_metadata`,
  `test_golden_real_conversations`, `test_golden_transcript_harness`,
  `test_full_copilot_capability_regression`, `test_greeting_status_simple_fast_paths`,
  `test_zero_provider_small_talk`, `test_zero_provider_performance_pass` → OK
- `python -m unittest discover tests` → **Ran 847 tests, OK** (828 prior + 19 new)

## Remaining limitations

- No true no-think AI verbalizer; P3 uses the deterministic capability renderer
  (documented future work).
- Foreign-script repair is best-effort (one known token map + residual-strip);
  unknown contaminated tokens fall back to the clean capability/safe answer.
- Truncation detection is heuristic (connector + stem lists); it is intentionally
  scoped to Azerbaijani non-evidence prose to avoid touching evidence answers.
