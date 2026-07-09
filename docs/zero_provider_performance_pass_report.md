# Zero-Provider Performance Pass Report

Date: 2026-07-03
Branch: `copilotv2`

## Goal

Ensure deterministic DSPM Copilot routes do not call Ollama/provider final
generation or translation, and ensure audit metadata reflects true provider
and translation usage.

## Provider and Translation Call Map

- Structured planner call: `backend/copilot/planner.py::plan_request` calls
  `call_ollama(..., json_mode=True)` only when `should_use_ai_planner` requires
  the AI planner. Heuristic deterministic routes return without that call.
- Final provider answer call: `backend/copilot/service.py::generate_answer`,
  `generate_general_answer`, and `generate_selected_item_answer` call
  `_call_ollama_with_language_retry` only for non-deterministic final prose.
- Azerbaijani translation call: `service._finalize_visible_answer` calls
  `translator.translate_to_azerbaijani(..., provider=call_ollama)` only when
  the answer is not already native Azerbaijani.
- Language retry call: `service._call_ollama_with_language_retry` can call
  `call_ollama` a second time if provider output fails language validation.
- Language understanding provider call: `language_understanding.understand_message`
  is deterministic. The optional provider helper is isolated in
  `understand_message_async`, which the main chat route does not use.
- Workflow executor provider call: `service._execute_workflow` reports
  `WorkflowResult.total_llm_calls`; deterministic skill workflows remain zero.
- Health/model status calls: explicit Ollama/model status routes may call
  `check_ollama_model_health`; this remains allowed by policy.
- Legacy/general fallback: `service.generate_general_answer` remains the
  provider-backed path for general non-DSPM/free-form questions. Raw count,
  list, finding, remediation, artifact, complaint, and known follow-up facts are
  covered by deterministic routes in the tested cases.

## Routes Verified Zero-Provider

Added `tests/test_zero_provider_performance_pass.py` covering:

- greeting/status: `salam`, `necesen`
- arithmetic: `5+5`
- capability: `neler edebilirsən?`
- finding count and severity subset count
- finding list: `show 3 critical findings`
- random known-finding step-by-step remediation
- riskiest item, manager summary, technical remediation
- risk-type breakdown
- previous-answer condense
- count-conflict explanation
- wrong-language complaint
- malformed-output complaint
- artifact full-link reuse
- cancel/reset topic

Each tested route patches planner, final, and language-understanding provider
calls as hard failures and asserts audit:

```text
provider_call_count == 0
provider_planning_called == false
provider_final_called == false
translator_called == false
language_understanding_mode == deterministic
```

## Code Changes

- `backend/copilot/service.py`
  - Passed deterministic `language_understanding_audit` into contract-route
    audit entries.
  - Added the same audit metadata to deterministic planner-execution branches:
    severity routes, list-plus-remediation, plural remediation follow-up,
    selected-item clarification, and selected-item deterministic answers.
  - Changed selected/final branch provider count accounting from boolean OR to
    additive counting for planner plus final calls.
- `backend/copilot/audit.py`
  - Prevented language-understanding telemetry from overwriting authoritative
    audit fields such as `response_language`, `provider_call_count`,
    `translator_called`, and `final_answer_mode`.
- `tests/test_zero_provider_performance_pass.py`
  - Added golden zero-provider budget tests for the Prompt 2 deterministic
    route list.

## Speed Improvements

No broad route rewrite was needed. The verified deterministic routes already
avoid provider and translation calls; the new suite prevents regressions and
the audit fix makes those zero-call budgets observable and trustworthy.

## Audit Metadata Changes

Converted deterministic factual and follow-up routes now consistently preserve:

```text
provider_call_count
provider_planning_called
provider_final_called
translator_called
language_understanding_mode
canonical_answer_used
answer_type
metric_name
```

The audit layer no longer allows language-understanding metadata to overwrite
the actual selected/response language or provider-budget fields.

## Tests Added or Updated

- Added `tests/test_zero_provider_performance_pass.py`.
- No dependency, cloud API, runtime tool, or main-branch changes were made.

## Commands Run

```powershell
git status --short --untracked-files=no | Select-Object -First 120
git branch --show-current
git log --oneline -8
python -m unittest tests.test_zero_provider_performance_pass -v
python -m compileall backend/copilot
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest tests.test_current_real_conversation_failure_fix tests.test_current_bad_conversation_regression tests.test_aggregate_scope_remediation -v
python -m unittest tests.test_prompt6_selected_finding_teaching tests.test_prompt7_language_lock_final_validator tests.test_previous_answer_rerender -v
python -m unittest discover tests
python -m unittest tests.test_chat_language_selector_backend.ChatLanguageSelectorBackendTests.test_selected_language_survives_non_contract_path_and_is_audited -v
python -m unittest discover tests
```

## Test Result

Final targeted results:

```text
python -m compileall backend/copilot
exit code 0

python -m unittest tests.test_zero_provider_performance_pass -v
Ran 5 tests in 1.847s
OK

python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
Ran 7 tests in 1.344s
OK

python -m unittest tests.test_professional_copilot_followups -v
Ran 12 tests in 2.160s
OK

python -m unittest tests.test_current_real_conversation_failure_fix tests.test_current_bad_conversation_regression tests.test_aggregate_scope_remediation -v
Ran 10 tests in 2.328s
OK

python -m unittest tests.test_prompt6_selected_finding_teaching tests.test_prompt7_language_lock_final_validator tests.test_previous_answer_rerender -v
Ran 13 tests in 1.675s
OK
```

First full discovery run found one audit merge regression:

```text
tests.test_chat_language_selector_backend.ChatLanguageSelectorBackendTests.
test_selected_language_survives_non_contract_path_and_is_audited
expected response_language ru, got en
```

Root cause: `language_understanding.response_language` overwrote the real audit
`response_language`. After fixing the merge:

```text
python -m unittest tests.test_chat_language_selector_backend.ChatLanguageSelectorBackendTests.test_selected_language_survives_non_contract_path_and_is_audited -v
Ran 1 test in 0.255s
OK

python -m unittest discover tests
Ran 644 tests in 55.143s
OK
```

## Remaining Limitations

- General non-DSPM/free-form questions still use provider final generation by
  design.
- Explicit Ollama/model status routes may still call model health checks by
  design.
- Some deterministic renderer evidence labels are still renderer-specific
  (`Skan:` vs `Mənbə: scan ...`), though the tested routes include scan or
  metric evidence as required.
- This pass did not add a per-request scan-report cache; current tests did not
  expose a duplicate-read correctness issue, and adding cache state would have
  been broader than needed for this prompt.
