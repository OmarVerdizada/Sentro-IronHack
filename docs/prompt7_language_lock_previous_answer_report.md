# Prompt 7 — Language Lock + Previous-Answer Re-render + Final Validator Report

Branch: `copilotv2` (local only; no push, `main` untouched).

## 1. What Was Broken

- Selected UI language was not authoritative at final output: English paragraphs
  and ASCII-Azerbaijani prose could leak under an Azerbaijani lock.
- `Az əvvəl verdiyin cavabı Azərbaycan dilində ver` returned a generic complaint
  repair instead of re-rendering the previous answer.
- Language complaints (`... niyə ingilis dilində danışırsan?`) could fall through
  to the legacy retrieval path and pull dashboard data / hijack a selected finding.
- `_complaint_repair_answer` contained ASCII-Azerbaijani prose and a "scan data"
  aside.

## 2. Root Causes

- No terminal (final) language validator ran after deterministic/provider/fallback
  answers; per-branch localization was inconsistent across ~15 return points in
  `handle_chat`.
- There was planner scaffolding (`translate_previous_answer`, `needs_previous_answer`)
  but no deterministic route that re-rendered from the stored previous answer.
- Language-complaint messages had no dedicated non-retrieval route.
- ASCII-AZ prose was hardcoded in `service.py::_complaint_repair_answer`.

## 3. Files Changed

- `backend/copilot/language_validator.py` — **new** terminal validator + AZ polish.
- `backend/copilot/service.py` — terminal-validator wrapper around `handle_chat`
  (impl renamed `_handle_chat_impl`); early previous-answer re-render route; early
  language-complaint route; previous-answer re-render helpers; fixed
  `_complaint_repair_answer` Azerbaijani text.
- `backend/copilot/session_context.py` — store `last_answer_text`,
  `last_answer_language`, and `answer_type` / `items` in the structured payload.
- `backend/copilot/audit.py` — `**extra` allow-listed audit fields for language
  validation and previous-answer re-render.
- `tests/test_prompt7_language_lock_final_validator.py` — **new**.
- `tests/test_previous_answer_rerender.py` — **new**.
- `tests/test_language_complaint_routes.py` — **new**.
- Docs + index updates.

## 4. Final Language Validator Behavior

`ensure_final_response_language(text, target_language)` runs in the public
`handle_chat` wrapper, after the full pipeline and before the response is returned:

- Azerbaijani: polish ASCII-AZ tokens, then validate. If a full English paragraph
  or a known English fallback marker remains **and** the text has no Azerbaijani
  content, replace it with a safe Azerbaijani fallback
  (`LANGUAGE_LOCK_FALLBACK_AZ`). Mixed content is returned polished.
- English / Russian: returned unchanged (upstream renderers localize these); the
  validator never rewrites a Russian fallback into English or Azerbaijani.
- The wrapper re-applies `mask_sensitive_text` after language enforcement, so
  security masking remains active last.

`validate_response_language` is conservative: it only flags full English
paragraphs, explicit English markers, and the ASCII-AZ violation tokens. Technical
tokens (`API key`, `JWT`, `IBAN`, `PCI`, `DLP`, `risk score`, `scan`, `finding`,
severity labels, file names) never trigger a violation.

## 5. Azerbaijani Polish Behavior

`polish_azerbaijani_prose` deterministically corrects a small known set of
ASCII-AZ prose tokens (e.g. `secilmis`→`seçilmiş`, `istifade`→`istifadə`,
`sualini`→`sualını`, `yazin`→`yazın`, `gore`→`görə`, `eded`→`ədəd`,
`tapinti`→`tapıntı`, `melumat`→`məlumat`, `etmirem`→`etmirəm`). It preserves
capitalization and skips filenames and identifiers: a word adjacent to `_`/`-`, a
word preceded by `.`, or a word followed by `.<alnum>` (extension) is left intact
(so `melumat.txt`, `report.gore`, `api_key`, `high-risk` are not altered), while
sentence-final words before a period are still corrected.

## 6. Fallback Localization Changes

- `_complaint_repair_answer` Azerbaijani text rewritten with proper Azerbaijani
  letters and no fake dashboard prefix.
- No generic fallback prepends `Mövcud dashboard məlumatlarına əsasən` /
  `DSPM dashboardına əsasən` / `According to the DSPM dashboard` (verified absent
  in `backend/copilot`).
- Provider-unavailable fallbacks remain localized (`PROVIDER_UNAVAILABLE_AZ/EN/RU`).

## 7. Previous-Answer Re-render Behavior

Detected early (before any retrieval) by `_detect_previous_answer_rerender`, which
requires an answer reference (`cavab`/`answer`/`ответ`) + a previous/demonstrative
modifier + a render verb or language token. It never fires for a language switch
like `gəl ingilis dilində danışaq`.

`_rerender_previous_answer` (deterministic, offline, no dashboard retrieval):

1. If a stored structured payload with items exists and its `answer_type` is a
   remediation/step-by-step type → re-render via `render_step_by_step_remediation`
   (preserving scan/finding evidence, no rotation for non-credential types).
2. Else if items exist → re-render a compact finding list.
3. Else if previous answer text exists → for Azerbaijani, use a deterministic
   phrasebook translation if available, otherwise return a safe
   "cannot fully recreate" Azerbaijani message (never dumping English).
4. Else → ask the user to provide the text/question.

The requested output language comes from the message (e.g. "in English"), else the
selected language.

## 8. Session Storage Changes

`build_context` now stores `last_answer_text` (sanitized, capped 1200 chars),
`last_answer_language`, and, for findings answers, `answer_type` + `items` in
`last_answer_structured_payload`. Step-by-step remediation answers are tagged
`answer_type="step_by_step_remediation"` so a later re-render reproduces them.
Only sanitized/masked text is stored; raw secret values are not.

## 9. Complaint / Language-Complaint Behavior

`_detect_language_complaint` catches grievances (`niyə ... ingilis`,
`ingiliscə yazdın`, `azərbaycanca yaz`, `azərbaycan dili seçənəyi ...`) but not
language switches or previous-answer requests. It returns a short localized apology
(`_LANGUAGE_COMPLAINT_ANSWERS`), performs no retrieval, uses no selected-finding
context, and no provider call.

## 10. Audit Metadata Added

`log_interaction` accepts allow-listed extra fields: `language_validator_applied`,
`language_validator_passed`, `language_validator_repaired`,
`language_validator_violations`, `previous_answer_rerender_used`,
`previous_answer_source`, `previous_answer_payload_type`,
`provider_translation_called`. The wrapper also attaches a `language_validator`
block to `ChatResponse.metadata`. No raw secrets/prompts/reasoning are logged.

## 11. Tests Added / Updated

- `tests/test_prompt7_language_lock_final_validator.py` — 5 tests (English-paragraph
  rejection, ASCII-AZ polish, technical tokens allowed, no fake dashboard prefix,
  end-to-end step-by-step passes the validator with no secret leakage).
- `tests/test_previous_answer_rerender.py` — 4 tests (structured remediation payload,
  text fallback, no previous answer, re-render wins over complaint repair).
- `tests/test_language_complaint_routes.py` — 3 tests (AZ complaint no retrieval,
  EN selected returns English, Russian provider-unavailable fallback stays Russian).

## 12. Commands Run

```
python -m compileall backend/copilot
python -m unittest tests.test_prompt7_language_lock_final_validator -v
python -m unittest tests.test_previous_answer_rerender -v
python -m unittest tests.test_language_complaint_routes -v
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_limit_parser_intent_router \
  tests.test_ai_planner_structured_decision tests.test_ai_planner_validation \
  tests.test_ai_planner_routing_preserves_fast_paths tests.test_random_next_unshown_selection \
  tests.test_session_selection_memory tests.test_followup_another_one \
  tests.test_remediation_type_mapping tests.test_step_by_step_remediation_renderer \
  tests.test_prompt6_selected_finding_teaching
python -m unittest tests.test_conversation_critical_failures tests.test_conversation_failure_repro \
  tests.test_language_final_fixes tests.test_required_copilot_capabilities tests.test_dashboard_data_tooling \
  tests.test_copilot_contract_layer tests.test_copilot_contract_integration \
  tests.test_session_complaint_resolver tests.test_chat_language_selector_backend \
  tests.test_multilingual_response_language_lock tests.test_language_lock_no_bad_prefix \
  tests.test_full_copilot_capability_regression
python -m unittest discover tests
```

## 13. Test Results

- New Prompt 7 tests: 12 passed (5 + 4 + 3).
- Prompt 2–6 targeted suites: 74 passed.
- Language / conversation regression suites: 106 passed.
- Full discovery: **596 tests passed** (was 584 at Prompt 6; +12 new).
- `compileall backend/copilot`: passed.

## 14. Remaining Limitations

- The previous-answer text fallback for free-form prose is deterministic only: it
  uses the phrasebook or a "cannot fully recreate" message rather than a
  provider-based translation, to stay offline and avoid English leakage. Structured
  payloads (findings / remediation) are re-rendered natively.
- The terminal validator is a conservative heuristic, not full linguistic
  detection; it enforces Azerbaijani actively and leaves English/Russian to
  upstream localization.
- Russian rendering parity is partial: deterministic fallbacks are localized, but
  full Russian re-rendering of every payload type is not implemented.
- No UI/manual testing was performed; results are from the automated suite only.
