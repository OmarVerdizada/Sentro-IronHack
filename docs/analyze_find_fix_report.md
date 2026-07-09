# Analyze, Find, Fix Report

Date: 2026-07-01
Branch: `copilotv2`
Scope: local `DSPM_Project-main - owl` worktree only. No GitHub pull, push, merge, rebase, or main-branch work was performed.

## Active Copilot Flow

The running app is the Python/FastAPI backend plus static frontend:

`frontend/app.js -> /api/v1/copilot/chat -> backend/copilot/router.py -> backend/copilot/service.py::handle_chat`

The active Copilot backend then routes through language/intent understanding, canned deterministic responses, workflow/planner paths, bounded DSPM tools, renderers, guardrails, session context, and audit logging. Ollama remains the local provider for routes that need model generation. There is no active Firecrawl provider in the runtime path.

## Baseline

Before the production fix:

- `python -m compileall backend/copilot` passed.
- `python -m unittest discover tests` passed with 377 tests.
- A route-level hard-blocked provider probe showed small-talk, capability, unsupported Cyrillic, noisy Azerbaijani DSPM, and plural remediation follow-up could complete without external providers.
- The real issue found was audit observability, not answer routing: deterministic Azerbaijani critical-list answers reported `translator_called=True` even though `provider_call_count=0` and `final_answer_mode="deterministic_list"`.

## Search Findings

Static searches covered the requested areas:

- Azerbaijani small-talk/status variants are present in `backend/copilot/language.py`, `backend/copilot/az_canned.py`, `backend/copilot/language_understanding.py`, and tests.
- Noisy/transliterated Azerbaijani DSPM phrases such as `sen ne isler gore bilirsen qaa`, `qaqa kritk alertleri goster ve nece duzeltmeliyem de`, and `mene 3 kritik tapinti goster` are covered in active tests.
- Cyrillic/Russian input is treated as unsupported language through `backend/copilot/az_canned.py`.
- Broken Azerbaijani/Turkish fragments such as `Lütfen`, `buraxılıram`, and `başa təsir` are present in blocklists, tests, and historical docs, not as intended active output.
- `<think>` stripping and `/no_think` enforcement are present in `backend/copilot/guardrails.py`, `backend/copilot/prompts.py`, `backend/copilot/planner.py`, `backend/copilot/translator.py`, `backend/copilot/language_understanding.py`, and tests.
- Audit fields `provider_call_count`, `provider_planning_called`, `provider_final_called`, `translator_called`, and `final_answer_mode` are wired through active audit code and tests.

Older status documents still mention a pre-fix `necəsən` route gap. The new regression tests verify that gap is now covered at route level.

## Fix Applied

### Audit translator flag

File:

- `backend/copilot/service.py`

Change:

- In the deterministic general/list audit path, `translator_called` now requires an actual final provider call:
  - before: `translator_called=target_language == "az"`
  - after: `translator_called=target_language == "az" and provider_final_called`

Why:

- The field is used for provider-call observability. A deterministic Azerbaijani list response should not be reported as translator/provider usage when `provider_call_count=0`.

I checked similar occurrences before broadening the patch. Teaching and functional answer paths call `_finalize_visible_answer()`, which can call the Azerbaijani translator, so those flags were left intact.

## Tests Added

File:

- `tests/test_analyze_find_fix_regression.py`

Coverage:

- Unicode and ASCII Azerbaijani status fast paths:
  - `necəsən`, `necesen`, `özün necəsən`, `ozun necesen`, `nə var nə yox`, `ne var ne yox`
- Azerbaijani capability and complaint/language-friction fast paths:
  - `sen ne isler gore bilirsen qaa`
  - `sən nə işlər görə bilirsən qa`
  - incomplete `azerbaycan dilind...` complaint-style input
- Noisy Azerbaijani DSPM list plus remediation:
  - `qaqa kritk alertleri goster ve nece duzeltmeliyem de`
  - follow-up `and recommendation`
- Unsupported Cyrillic:
  - `привет`
- Bad translator output and hidden reasoning cleanup:
  - blocks `Lütfen`, `buraxılıram`
  - strips `<think>...</think>`
- No overmatching:
  - `senior risk analyst`
  - `scan compliance report`
  - `critical finding`
- Qwen3 local profile:
  - `qwen3:1.7b`, bounded timeout/prediction settings, `think: false`
- Regression for the fixed bug:
  - deterministic Azerbaijani list answer has `final_answer_mode="deterministic_list"`, `provider_call_count=0`, and `translator_called=False`.

## Verification

Commands run successfully:

```powershell
python -m compileall backend/copilot
python -m unittest tests.test_analyze_find_fix_regression -v
python -m unittest tests.test_conversation_critical_failures -v
python -m unittest tests.test_language_understanding_ai_assisted tests.test_qwen3_1_7b_fast_profile tests.test_zero_provider_small_talk tests.test_language_final_fixes -v
python -m unittest discover tests
python scripts\benchmark_copilot.py
```

Results:

- `tests.test_analyze_find_fix_regression`: 8 tests passed.
- `tests.test_conversation_critical_failures`: 33 tests passed.
- Combined language/profile/small-talk tests: 54 tests passed.
- Full suite: 385 tests passed.
- Benchmark: all routes passed; latest run had P95 around 31-32ms for all benchmarked routes, including posture, below the 50ms/200ms targets.

Targeted test modules requested in older prompts but absent locally:

- `tests/test_azerbaijani_ux_repair.py` is not present.
- `tests/test_canned_response_cache.py` is not present.

Available equivalent coverage is in `tests/test_analyze_find_fix_regression.py`, `tests/test_zero_provider_small_talk.py`, `tests/test_qwen3_1_7b_fast_profile.py`, `tests/test_language_final_fixes.py`, and `tests/test_language_understanding_ai_assisted.py`.

## Manual Route-Level Probe

A TestClient probe with Ollama/planner/language-understanding provider calls patched to raise confirmed these routes complete without provider use:

- `necəsən`
- `özün necəsən`
- `nə var nə yox`
- `sən nə işlər görə bilirsən qa`
- incomplete Azerbaijani language complaint input
- `привет`
- `qaqa kritk alertleri goster ve nece duzeltmeliyem de`
- follow-up `and recommendation`

No browser UI or real production deployment was tested in this pass.

## Remaining Notes

- The worktree contains large unrelated deletions under `Claude/...` and unrelated untracked docs. They were not modified for this task and should not be staged with this fix.
- Some historical docs still describe older failures. They are intentionally left as historical artifacts.
- Some selected-item/detail routes still use Ollama by design. This is acceptable under the local/offline requirement because Ollama remains the default provider and no remote dependency was added.
- Firecrawl remains absent from the active runtime path.
