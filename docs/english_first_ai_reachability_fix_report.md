# English-First AI Reachability — Fix Report

## Files changed

```
frontend/app.js                       stop shipping a hardcoded "az" selector; omit selected_language so the backend detects the language
backend/copilot/capability_registry.py  concise positive capability answer by default; verbose supported/unsupported only on include_limitations; asks_about_limitations()
backend/copilot/service.py            import capability_registry; capability route passes include_limitations when the user asks about limits
backend/copilot/language_service.py   detect_language_complaint() catches "why are you speaking/answering in <language>"; English complaint acknowledgement wording
backend/copilot/conversation_polish.py  capability-social recovery uses the response language, not hardcoded "az"
tests/test_english_first_ai_reachability.py   new (11 tests)
tests/test_copilot_contract_integration.py    updated capability assertion (concise)
tests/test_full_copilot_capability_regression.py  updated capability assertion (concise)
tests/test_copilot_contract_layer.py          updated capability assertion (concise + include_limitations)
docs/english_first_ai_reachability_analysis_report.md  new
docs/english_first_ai_reachability_fix_report.md       new
```

## Fixes implemented

1. **Frontend English-first:** `frontend/app.js` no longer forces
   `selected_language: "az"`. `COPILOT_DEFAULT_LANGUAGE` is `null` and the chat
   payload omits `selected_language` unless a real selection exists, so the
   backend decides the language from the current message.
2. **Concise capability:** `render_capabilities()` returns a one-line positive
   statement by default (EN/AZ/RU); the "supported/unsupported" breakdown and
   internal backend limitations are shown only when the user asks about
   limitations (`asks_about_limitations()` + `include_limitations=True`).
3. **English language-complaint routing:** `detect_language_complaint()` now
   recognizes grievances about the language the assistant is speaking/answering
   in, so "Why u speaking at azerbaijani?" routes to `language_complaint` and is
   answered in English (the current message language).
4. **Polish language correctness:** the capability-social recovery branch uses
   the response language instead of a hardcoded Azerbaijani capability answer.

No change broadened `provider_final`. The controlled verbalizer remains the
primary path for safe natural routes when the provider is healthy; Azerbaijani
canned text is fallback-only and never used for English input.

## Tests added

`tests/test_english_first_ai_reachability.py` (11 tests): hello→English,
repeated hello varies in English, English status, concise positive English
capability, English language complaint, Azerbaijani still works for Azerbaijani
input, current-turn beats previous, English remediation follow-up
(`provider_final_called=false`), unknown fresh session → English, controlled
verbalizer reachable + called when healthy (`provider_final_called=false`), and
English fallback when the provider is unhealthy.

## Commands run

```bash
python -m compileall backend/copilot
python -m unittest tests.test_english_first_ai_reachability
python -m unittest tests.test_language_runtime_dynamic_english_first \
  tests.test_p4ab_structured_followup_regression \
  tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback \
  tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation \
  tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage \
  tests.test_p4a_brainmap_provider_policy tests.test_model_selection_config \
  tests.test_model_status_route tests.test_provider_health_circuit_breaker \
  tests.test_multilingual_response_language_lock tests.test_chat_language_selector_backend \
  tests.test_copilot_contract_layer tests.test_copilot_contract_integration \
  tests.test_full_copilot_capability_regression
python -m unittest discover tests
```

## Full test result

- Targeted bundle (reachability + language runtime + P4A/P4B/P4AB + provider +
  model + selector/capability suites): 103 tests, OK.
- `python -m unittest discover tests`: **Ran 940 tests, OK (0 failures)**.

## Before / after

```
Hello                        before: Salam! DSPM riskləri…        after: English greeting
Hello (again)                before: Yenə Salam…                  after: different English greeting
How are u?                   before: Yaxşıyam, sağ ol…            after: English status reply
What can u do?               before: Dəstəklənir/Dəstəklənmir …   after: concise positive English capability
Why u speaking at azerbaijani? before: Cavabı Azərbaycan dilində…  after: English acknowledgement (language_complaint)
salam / necəsən / nə edə…    unchanged: Azerbaijani
salam → What can you do?     after: Azerbaijani, then English (current-turn wins)
Hello → nə edə bilirsən?     after: English, then Azerbaijani
```

## Remaining limitations

- A genuine UI language selector, if reintroduced, remains authoritative by
  design; the current fix relies on the frontend not shipping a spurious default.
- "???" is rejected by input validation (English-tagged, no answer body) rather
  than returning a verbalized clarification; it defaults to English, which meets
  the requirement, but is not a natural-language clarification.
- The limitations breakdown is reachable only from the capability route that has
  the raw message; the generic capability fallback renderer always returns the
  concise positive answer.
