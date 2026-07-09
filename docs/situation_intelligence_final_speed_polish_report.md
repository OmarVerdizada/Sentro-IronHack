# Situation Intelligence Final Speed and Polish Report

Date: 2026-07-05
Branch: `copilotv2`

## Diagnosis

Prompt 8G found that Situation Intelligence already had the right policy objects and provider-role split, but runtime metadata was not consistently surfaced.

- `SpeedBudget` existed in `situation_policy.py`, but most response metadata exposed only `situation_speed_budget_ms`; total timeout, provider timeout, max words, and answer length were not consistently visible.
- Verbalizer timeout/validation fallback metadata marked fallback correctly, but `verbalizer_call_count` counted only accepted provider output. For runtime auditing, this was tightened to count provider attempts when the feature gate is enabled and the situation is eligible.
- Arbiter metadata showed that the arbiter ran, but role-budget fields did not distinguish its classifier-provider attempt from final-provider usage.
- Response length was enforced by local social drafts and tests, but not measured centrally.
- Existing fallback wording was safe, but unknown clarification copy was polished to the requested short Azerbaijani/English text.

## Fixes Applied

- Added `backend/copilot/situation_runtime.py` for safe runtime metadata helpers:
  - response word count and length class;
  - speed-budget metadata;
  - provider role-budget summary;
  - short-answer helper for bounded future use.
- Updated `backend/copilot/situation_policy.py` timeout metadata:
  - arbiter/classifier provider timeout: 2000 ms;
  - verbalizer provider timeout: 1500 ms.
- Updated `backend/copilot/verbalizer.py`:
  - timeout/validation fallback now counts the attempted verbalizer role;
  - metadata includes provider budget total/roles and timeout/max-word fields;
  - provider final/planner/translator flags remain false.
- Updated `backend/copilot/service.py`:
  - response metadata now includes `response_word_count` and `response_length_class`;
  - contract/canned/meta no-provider paths preserve role-budget fields;
  - arbiter responses emit `arbiter_call_count`, `arbiter_timeout_ms`, fallback flags, and provider-role summary;
  - factual contract routes get measured but are not shortened or verbalized.
- Updated `backend/copilot/audit.py`:
  - audit allowlist preserves safe speed, response-length, fallback, and role-budget fields;
  - default role-budget metadata is present even when all counts are zero.
- Updated `backend/copilot/situation_arbiter.py`:
  - default clarification wording is short and localized.
- Added `scripts/copilot_situation_runtime_smoke.py`, a manual local-provider smoke script.
- Added `tests/test_situation_runtime_hardening.py`.

## Speed Budget Behavior

Safe metadata now includes:

- `situation_speed_budget_ms`
- `situation_provider_timeout_ms`
- `situation_total_timeout_ms`
- `situation_max_answer_words`
- `situation_max_output_tokens`
- `arbiter_timeout_ms`
- `verbalizer_timeout_ms`

These are metadata/reporting hardening changes. They do not add a new scheduler or architecture layer.

## Timeout and Fallback Behavior

- Arbiter wrapper remains capped at 2000 ms and falls back to deterministic clarification.
- Verbalizer wrapper remains capped at 1500 ms and falls back to local micro-verbalization.
- Timeout and invalid-output fallbacks set explicit fallback metadata.
- No arbiter/verbalizer path can become a provider-final answer.

## Response Length Behavior

Metadata now reports:

- `response_word_count`
- `response_length_class` (`short`, `medium`, `long`)

Strict shortening is asserted for social, clarification, safety, language, and external-world paths. Factual list/count routes are measured but not blindly shortened.

## Provider Role-Budget Semantics

`provider_call_count` and `provider_role_budget_summary.provider_call_count` now mean total provider role attempts across:

- verbalizer
- arbiter
- planner
- final provider
- translator

Role-specific fields show exactly where budget was spent. A verbalizer or arbiter fallback can therefore have `provider_call_count == 1` while `provider_final_called == false`.

## Runtime Guarantees Preserved

- Factual DSPM routes remain deterministic and no-provider-final.
- Factual count/list answers are not passed through the verbalizer.
- Social/meta remains zero-provider by default when `COPILOT_FAST_VERBALIZER` is off.
- Provider verbalizer remains gated by `COPILOT_FAST_VERBALIZER=1`.
- Safety and language/malformed-output routes remain deterministic and not verbalized.
- No shell/Git/file/browser/MCP/code-execution tools were exposed.
- No dependencies, cloud APIs, web access, or external APIs were added.

## Smoke Scripts

- `scripts/copilot_verbalizer_smoke.py`: ran successfully; local provider attempts timed out safely and fallback passed.
- `scripts/copilot_situation_runtime_smoke.py`: added; ran and skipped cleanly because local provider health returned `model_timeout/model_timeout`.

## Tests Added or Updated

- Added `tests/test_situation_runtime_hardening.py` with 14 focused hardening tests.
- Updated `tests/test_golden_situation_intelligence.py` to reflect provider-attempt role-budget semantics for invalid verbalizer fallback and arbiter turns.

## Commands Run

- `git status`
- `git branch --show-current`
- `git log --oneline -10`
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_situation_runtime_hardening -v`
- `python -m unittest tests.test_golden_situation_intelligence -v`
- Requested targeted Situation/verbalizer/dispatcher suites
- Requested golden/planner/language/workflow/canonical/MVP suites
- `python -m unittest discover tests`
- `python scripts/copilot_verbalizer_smoke.py`
- `python scripts/copilot_situation_runtime_smoke.py`

## Full Test Result

- Baseline before edits: compile passed; `tests.test_golden_situation_intelligence` passed.
- New hardening suite: `Ran 14 tests ... OK`.
- Final full discovery: `Ran 798 tests in 80.746s ... OK`.

## Remaining Limitations

- This pass reports/enforces bounded path metadata; it does not implement a global runtime timeout supervisor.
- Planner/final-provider legacy paths are not rewritten.
- Real provider quality was not benchmarked; smoke verified safe timeout/fallback behavior only.
- Some existing console output still displays mojibake due Windows encoding, but active tested runtime strings pass existing language guards.

## Recommended Next Step

Do not add another Situation Intelligence architecture layer immediately. Next work should be a small runtime observability pass only if product telemetry needs latency percentiles outside tests.
