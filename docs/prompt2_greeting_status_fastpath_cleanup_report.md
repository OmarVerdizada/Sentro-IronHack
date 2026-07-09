# Prompt 2 Greeting/Status Fast-Path Cleanup Report

## What Was Broken
- `salam` and status phrases such as `necəsən` / `necesen` were collapsed into the same greeting route.
- The contract route returned status text for a greeting, so `salam` could answer with `Yaxşıyam, sağ ol...`.
- The contract route runs before `az_canned`, so inconsistent canned text could be shadowed by the earlier contract answer.
- Azerbaijani translation fallback used dashboard wording even when no dashboard data was used.
- The Azerbaijani count phrase `neçə ədəd ... tapıntı` was not reliably treated as a severity count route.

## Root Cause
- `backend/copilot/intent_router.py` mixed greeting and status patterns in one `greeting` intent.
- `backend/copilot/service.py::_contract_answer_for_non_dspm()` had a wrong Azerbaijani greeting answer.
- `backend/copilot/az_canned.py` had overlapping legacy greeting/status text that could conflict with the active contract route.
- `backend/copilot/translator.py::_safe_az_translation_fallback()` used `Mövcud dashboard məlumatlarına əsasən` as a generic fallback prefix.

## Files Changed
- `backend/copilot/intent_router.py`
- `backend/copilot/service.py`
- `backend/copilot/az_canned.py`
- `backend/copilot/answer_validator.py`
- `backend/copilot/translator.py`
- `tests/test_greeting_status_simple_fast_paths.py`
- `tests/test_language_final_fixes.py`
- `tests/test_analyze_find_fix_regression.py`
- `tests/test_language_understanding_ai_assisted.py`

## Greeting/Status Split
- `salam`, `Salam`, `hello`, and `hi` route as `greeting`.
- `necəsən`, `necesen`, `özün necəsən`, `nə var nə yox`, and English status variants route as `small_talk_status`.
- Mixed phrases such as `salam necəsən` route as `greeting_status`.
- All three paths are deterministic contract/canned paths with zero provider calls and zero DSPM tool calls.

## Simple Arithmetic And General Prefix Check
- Existing simple arithmetic fast paths remain deterministic and clean.
- Regression tests cover `5+5` and `5 üstəgəl 5` with no dashboard prefix, no provider call, and no tool call.
- General non-DSPM prompts are not given fake dashboard wording. The Azerbaijani translation fallback now uses a neutral `Azərbaycanca cavab:` prefix.
- Dashboard wording remains allowed for actual dashboard/data routes such as severity counts.

## Tests Added Or Updated
- Added `tests/test_greeting_status_simple_fast_paths.py` with Prompt 2 coverage.
- Updated language fallback tests to assert the neutral non-dashboard fallback prefix.
- Confirmed existing general-question, arithmetic, retrieval-gate, contract-layer, canned/small-talk, and full unittest coverage.

## Commands Run
- `git status`
- `git branch --show-current`
- `git log --oneline -5`
- `python -m unittest tests.test_greeting_status_simple_fast_paths -v`
- `python -m unittest tests.test_general_question_no_dashboard_prefix -v`
- `python -m unittest tests.test_simple_arithmetic_fast_path -v`
- `python -m unittest tests.test_retrieval_gate_no_random_dashboard -v`
- `python -m unittest tests.test_copilot_contract_layer -v`
- `python -m unittest tests.test_language_final_fixes -v`
- `python -m unittest tests.test_gemma3n_e4b_fast_profile -v`
- `python -m unittest tests.test_zero_provider_small_talk -v`
- `python -m unittest tests.test_copilot_mvp.CopilotMvpTests.test_export_without_report_does_not_fake_pdf -v`
- `python -m compileall backend/copilot`
- `python -m unittest discover tests`
- `rg` static searches for dashboard-prefix, greeting/status, arithmetic/general route, and Azerbaijani canned text phrases.

## Remaining Issues Deferred
- P3: negation-aware limit parsing and `1 ədəd random` behavior.
- P4: AI planner as structured decision-maker.
- P5: random/next-unshown finding selection and session memory selection mode.
- P6: type-aware step-by-step remediation renderer.
- P7: full selected-language lock, previous-answer re-render, and terminal language validator.
