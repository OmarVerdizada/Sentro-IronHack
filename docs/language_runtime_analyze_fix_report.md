# Language Runtime — Analyze & Fix Report

## Problem found

A fresh-session English message was answered in Azerbaijani:

```
User: hello
Copilot: Salam, buradayam. Hansı riskə baxaq?
```

English social, capability, model-status, meta, and DSPM/remediation inputs all
drifted to Azerbaijani. Azerbaijani had effectively become the global default.

## Root causes

1. **`service._resolve_answer_language` ignored detection and defaulted to
   Azerbaijani.** For any message without a UI selector it returned `"az"`,
   never consulting the detected language. This is the primary cause — every
   English message resolved to `az`, and `target_language` is threaded into
   every route, renderer, brainmap, and the verbalizer.
2. **Controlled-verbalizer fallback variants only existed for Azerbaijani**
   SOCIAL / CAPABILITY / ASSISTANT_BEHAVIOR_META families. With the language
   already forced to `az`, greetings rendered the Azerbaijani "Salam, buradayam"
   variant.
3. **No English-side language enforcement.** `validate_mixed_language` returned
   OK immediately for any non-Azerbaijani target, so Azerbaijani canned
   fragments could leak into an English answer unchecked.
4. **Detection gaps.** Common English greetings/meta ("hello", "hi", "thanks",
   "model", "status") detected as `unknown`, and "answer in english" was not a
   recognized explicit switch (its Azerbaijani counterpart was).
5. **Secondary Azerbaijani defaults**: `language_service.resolve_language`
   defaulted to `az`; one verbalizer marker helper appended an Azerbaijani
   sentence regardless of language.

## Files changed

```
backend/copilot/language_runtime.py        (new) central LanguageDecision runtime
backend/copilot/service.py                 use runtime; thread decision to brainmap/audit
backend/copilot/response_brainmap.py       carry + emit language decision metadata
backend/copilot/controlled_verbalizer.py   English/Russian prompt rules + EN fallbacks; guard AZ marker
backend/copilot/language_service.py        English/Russian leakage guard; resolve_language default -> en
backend/copilot/language.py                detection word lists (EN social/meta + AZ slang)
backend/copilot/language_detector.py       explicit English switch phrases
tests/test_language_runtime_dynamic_english_first.py   (new)
tests/test_speed_polish.py                 update EN follow-up expectation
tests/test_full_copilot_capability_regression.py       update EN message expectations
```

## Fixes implemented

- New `LanguageDecision` + `decide_language()` runtime encoding the current-turn
  policy (UI selector > explicit override > clear detection > lock > inherit >
  English default).
- `_resolve_answer_language` delegates to the runtime; the UI selector (live or
  persisted) stays authoritative.
- Brainmap now records `brainmap_language`, `brainmap_response_language`,
  `brainmap_language_source`, `brainmap_language_confidence`; language always
  equals the resolved response language.
- Controlled verbalizer: explicit English/Russian prompt rules; English SOCIAL,
  CAPABILITY, and ASSISTANT_BEHAVIOR_META fallback variants; the Azerbaijani
  capability marker is guarded to `az` only. The verbalizer still takes its
  language from the brainmap and never decides it.
- English/Russian answers are checked for Azerbaijani canned leakage and fall
  back to a safe same-language message when leakage is detected.
- Detection recognizes common English social/meta/model-status tokens and the
  "answer in english" switch; a few Azerbaijani slang tokens added.

## Tests added

`tests/test_language_runtime_dynamic_english_first.py` (22 tests): English-first
fresh session, Azerbaijani still supported, current-turn beats previous,
ambiguous inheritance, selector/explicit override precedence, brainmap language
metadata, verbalizer language rules and English fallback with no Azerbaijani
leakage, English-route leakage blocking.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_language_runtime_dynamic_english_first -v
python -m unittest tests.test_chat_language_selector_backend tests.test_greeting_status_simple_fast_paths \
                   tests.test_zero_provider_small_talk tests.test_multilingual_response_language_lock
python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage \
                   tests.test_p4a_brainmap_provider_policy tests.test_p4b_controlled_verbalizer_runtime \
                   tests.test_p4b_verbalizer_timeout_fallback tests.test_p4b_natural_variation_policy \
                   tests.test_p4b_brainmap_validation tests.test_model_status_route tests.test_provider_health_circuit_breaker
python -m unittest discover tests
```

## Full test result

`python -m unittest discover tests`: **Ran 920 tests — OK (0 failures)**.

Targeted language/brainmap/verbalizer/model-status suites: all pass. The new
`tests/test_language_runtime_dynamic_english_first.py` (22 tests) passes.

Existing tests updated to the English-first, per-message-language policy (they
previously encoded the Azerbaijani-default behavior):

```
tests/test_copilot_mvp.py
  test_no_data_state_returns_exact_fallback              English no-data fallback
  test_list_task_survives_ollama_failure                English list on model outage
  test_details_task_returns_raw_evidence_when_model_fails English raw evidence
  test_pure_chat_model_failure_is_graceful              English model-unavailable text
  test_remediation_status_...insufficient               selected_language=en -> English fallback
tests/test_copilot_service.py
  test_numeric_limit_respected                          English list, limit honored
tests/test_copilot_contract_integration.py
  test_bad_transcript_routes_...current_message_language per-message language
tests/test_full_copilot_capability_regression.py
  test_known_bad_transcript_stays_deterministic_and_clean per-message language
tests/test_speed_polish.py
  test_known_finding_type_remediation_does_not_call_provider English remediation
```

`test_current_message_language_wins_until_explicit_lock` and
`test_language_preference_switches_and_persists` now pass unchanged: a
language-referencing message establishes a durable lock, ordinary greetings and
DSPM queries do not, and an explicit switch (imperative "Azərbaycanca cavab ver")
is honored.

## Before / after

```
hello                       before: Salam, buradayam...        after: English greeting
what can you do?            before: Azerbaijani capability     after: English capability
is the model working?       before: Azerbaijani status         after: English model status
random high finding         before: Azerbaijani list           after: English list
what should I do about this before: Azerbaijani remediation    after: English remediation
salam                       before: Azerbaijani                after: Azerbaijani (unchanged)
salam -> what can you do?   before: Azerbaijani, Azerbaijani   after: Azerbaijani, English
hello -> nə edə bilirsən?   before: Azerbaijani, Azerbaijani   after: English, Azerbaijani
??? (fresh)                 before: Azerbaijani                after: English clarification
```

## Remaining limitations

- Detection is deterministic/word-list based; brand-new slang in a fresh session
  with no prior language defaults to English.
- A UI language selection intentionally overrides current-turn detection
  (product contract: the selector is the user's explicit choice).
- The English-leakage guard is high-precision and does not deep-translate a
  leaked Azerbaijani answer; it replaces it with a safe same-language fallback.
