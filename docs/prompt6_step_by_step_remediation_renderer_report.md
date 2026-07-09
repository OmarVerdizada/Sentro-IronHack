# Prompt 6 — Type-Aware Step-by-Step Remediation / Teaching Renderer Report

Branch: `copilotv2` (local only; no push, `main` untouched).

## 1. What Was Broken

Every selected finding received the same generic remediation line regardless of
the detected data type, e.g.:

```
Tövsiyə: exposed secret dəyərlərini rotate et, lazımsız access-i məhdudlaşdır və remediation sonrası yenidən scan et.
```

This "rotate secrets" advice is wrong for `email`, `phone_number`, `credit_card`,
`iban`, `ml_finance_context`, `payroll_context`, and `confidential_keyword`
findings, which need masking / minimization / tokenization / governance instead.
There was also no true step-by-step teaching answer for requests like
`... nə etməliyəm step by step başa sal` / `... pillə pillə`.

## 2. Root Causes

Static, non-type-aware recommendation text in several renderers:

- `backend/copilot/service.py::_render_contract_list()` — one static
  `Tövsiyə: exposed secret dəyərlərini rotate et…` per item (the exact bad line).
- `backend/copilot/service.py::_deterministic_item_answer()` — static rotate line
  for remediation/explanation tasks.
- `backend/copilot/skill_renderers.py::render_finding_remediation()` and
  `render_finding_risk_explanation()` — static rotate line for unknown types.
- `_recommendation_for_types()` existed but was incomplete (no
  `ml_*_context`, `payroll_context`, `confidential_keyword`, no tokenization)
  and there was **no** dedicated step-by-step teaching renderer even though the
  planner already produced `needs_step_by_step`, `renderer="step_by_step_remediation"`,
  and intent `single_finding_step_by_step_remediation` (mapped to task
  `list_plus_remediation`).

## 3. Files Changed

- `backend/copilot/remediation_policy.py` — **new** deterministic policy module.
- `backend/copilot/skill_renderers.py` — new `render_step_by_step_remediation` /
  `render_finding_teaching_response`; `_recommendation_for_types`,
  `render_finding_remediation`, `render_finding_risk_explanation` now delegate to
  the policy.
- `backend/copilot/service.py` — `list_plus_remediation` branch renders
  step-by-step for a single finding when `needs_step_by_step`; SELECTED_ITEM
  remediation path renders step-by-step when `needs_step_by_step`;
  `_deterministic_item_answer` and `_render_contract_list` now type-aware.
- `tests/test_remediation_type_mapping.py` — **new** (policy).
- `tests/test_step_by_step_remediation_renderer.py` — **new** (renderer).
- `tests/test_prompt6_selected_finding_teaching.py` — **new** (end-to-end routing).
- `docs/prompt6_step_by_step_remediation_renderer_report.md` — this report.
- `00_Index/Open-Gaps.md`, `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md` — status updates.

## 4. Type-Aware Remediation Mapping

`remediation_policy.py` classifies risk types into ordered categories
(priority: credential → financial → personal → confidential → context):

| Category | Example types | Primary actions | Rotate? |
|---|---|---|---|
| credential | private_key, api_key, jwt, password, connection_string, token, secret, access_key | revoke/rotate, remove from file → secret manager, update services | **Yes** |
| financial | credit_card, iban, bank_account, payment_card | mask/tokenize, PCI/banking compliance review, remove copies | No |
| personal | email, phone_number, pii, personal_data | minimize, mask/anonymize, sharing/retention review | No |
| confidential | confidential_keyword, restricted, internal_only, sensitive_keyword | confirm classification, apply labels/DLP, remove from public | No |
| context | ml_finance_context, ml_hr_context, payroll_context, hr_context, finance_context | data-owner review, least privilege, retention review | No |
| unknown | any unrecognized type / empty | verify data type first, restrict access, minimize/mask, re-scan | No |

Rotation/revocation is emitted **only** when the `credential` category is present.
Mixed types combine actions (credential rotation + financial tokenization +
compliance) and steps are deduplicated by a stable step key.

## 5. Step-by-Step Renderer Structure

`render_step_by_step_remediation(finding, language="az", scan_id=None)` produces:

1. Selected finding header (name — severity — risk score) + risk types.
2. "Bu tapıntı nə deməkdir?" (what it means, category-aware).
3. "Niyə vacibdir?" (why it matters / impact, category-aware).
4. "Nə etməlisən? Addım-addım:" numbered, deduplicated, type-aware steps
   (verify → restrict → category-specific → clean/mask → re-scan → prevention).
5. "Yoxlama siyahısı:" checklist (credential/compliance items only when relevant).
6. Evidence line with scan id.

Integration points (all deterministic, no provider final answer):

- `plan.task_type == "list_plus_remediation"` + `needs_step_by_step` + exactly one
  item → step-by-step renderer (covers `random high alert … step by step başa sal`
  and `1 ədəd high alert üçün nə etməliyəm pillə pillə`).
- SELECTED_ITEM remediation task + `needs_step_by_step` → step-by-step renderer.
- Multiple items + step-by-step → concise per-item `render_list_plus_remediation`
  (now type-aware) to avoid oversized output.

## 6. Azerbaijani Output Notes

Primary language is Azerbaijani with proper letters (ə, ı, ş, ç, ö, ü, ğ). English
and Russian templates are provided for parity. The forbidden ASCII-AZ prose tokens
(`gore`, `eded`, `tapinti`, `istifade`, `secilmis`, `melumat`) are avoided in the
new module and renderer (verified by word-boundary grep and a test). Technical
tokens (DSPM, scan, finding, remediation, risk score, access, DLP, secret, token,
JWT, API key, PCI) are retained.

## 7. Safety / Redaction Behavior

- Only safe metadata is rendered: name, severity, risk score, risk types, scan id.
- Raw sample values (`sample`, `value`, `matched_text`, private key blocks) are
  never read into the answer.
- The final rendered string is additionally passed through
  `mask_sensitive_text` as defense-in-depth (test 11 confirms no raw
  secret / private-key material leaks).

## 8. Tests Added / Updated

- `tests/test_remediation_type_mapping.py` — 10 tests: category mapping, rotation
  only for credentials, mixed-type dedupe, unknown caution, checklist gating.
- `tests/test_step_by_step_remediation_renderer.py` — 10 tests: secret rotation,
  email/phone no rotation, card/iban tokenization, ml/payroll no rotation, mixed,
  unknown, AZ letters, no raw secret leakage, alias, nested shape.
- `tests/test_prompt6_selected_finding_teaching.py` — 4 end-to-end tests: random
  high step-by-step (single finding, no provider final), pillə-pillə AZ, non-step
  list stays concise, count route unchanged.

## 9. Commands Run

```
python -m compileall backend/copilot
python -m unittest tests.test_remediation_type_mapping -v
python -m unittest tests.test_step_by_step_remediation_renderer -v
python -m unittest tests.test_prompt6_selected_finding_teaching -v
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_limit_parser_intent_router \
  tests.test_ai_planner_structured_decision tests.test_ai_planner_validation \
  tests.test_ai_planner_routing_preserves_fast_paths tests.test_random_next_unshown_selection \
  tests.test_session_selection_memory tests.test_followup_another_one tests.test_skill_workflow
python -m unittest tests.test_conversation_critical_failures tests.test_conversation_failure_repro \
  tests.test_language_final_fixes tests.test_required_copilot_capabilities tests.test_dashboard_data_tooling \
  tests.test_copilot_contract_layer tests.test_copilot_contract_integration \
  tests.test_session_complaint_resolver tests.test_full_copilot_capability_regression
python -m unittest discover tests
```

## 10. Test Results

- New Prompt 6 tests: 24 passed (10 + 10 + 4).
- Prompt 2/3/4/5 + skill_workflow targeted suites: 108 passed.
- Related copilot regression suites: 91 passed.
- Full discovery: **584 tests passed** (was 560 at Prompt 5; +24 new).
- `compileall backend/copilot`: passed.

## 11. Deferred to Prompt 7

- Terminal language validator (authoritative selected-language enforcement at
  final output). Not implemented here.
- Previous-answer re-render / re-translation ("əvvəlki cavabı AZ ver"). Not
  implemented here.
- Some legacy ASCII-AZ prose remains in unrelated complaint-repair text
  (`_complaint_repair_answer`) and is a Prompt 7 language-lock concern.
