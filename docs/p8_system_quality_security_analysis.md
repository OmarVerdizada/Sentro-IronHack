# P8 — System quality & local-security analysis

Branch: `copilotv2` (main untouched, nothing pushed).

## Reports read

Read newest-first from `docs/`, verified against source/runtime (not taken on
trust):

- `copilot_native_pdf_composer_integration_report.md` — Copilot report requests
  attach a native `composer_action` (open_pdf_composer + scope) and reuse the
  frontend `buildExecutiveReportHtml`/`exportPdf` template; no separate PDF layer.
- `copilot_pdf_composer_scoped_reports_fix_report.md` — `report_model.py`
  Composer-aligned scoped model; `requested_report_scope`/`resolve_report_scope`;
  `detect_same_pdf_complaint`; scope-change detection so correction turns
  regenerate the correctly-scoped report instead of resending the same PDF.
- `copilot_artifact_signed_download_fix_report.md` — `dl_token` HMAC signed
  download; `require_artifact_principal`; token bound to `aid`/`tenant`/`sub`/`exp`.
- `p7_product_ux_artifact_verbalizer_report(.md)/analysis` — auth-safe relative
  artifact links, `detect_reports_feature_request` navigation, artifact-link
  intercept in `frontend/app.js`.
- `p6_runtime_consolidation_*`, `p5_core_runtime_fix_*` — route dispatcher
  priorities and repair ordering.
- `targeted_runtime_architecture_analysis.md`, `targeted_runtime_code_debt_report.md`,
  `dspm_ai_copilot_overall_report_en.md` — module map, debt, overall product goal.
- `model_upgrade_*`, `english_first_*`, `dspm_copilot_root_quality_*` — model
  strategy, English-first language runtime, root quality context.

## Baseline verification

- `python -m compileall backend` → clean.
- `python -m unittest discover tests` → **1071 pass, 1 fail** (pre-existing):
  `test_conversation_critical_failures.TestListPlusRemediationServiceExecution.test_together_request_returns_3_items`.

## Bug found (real, reproduced)

**Spelled-out plural counts misroute to single-finding remediation clarification.**

`handle_chat` runs `_handle_selected_finding_remediation_followup` *before*
`routing_authority.decide`. For a fresh conversation, `"Give it to me together.
three alert and recommendation"` triggers `_detect_action_advice_or_remediation_followup`
(contains "recommendation"), no finding is selected, and none of the escape
guards match — so it returns the single-finding clarification
(`_SELECTED_REMEDIATION_CLARIFICATION`) instead of a 3-item list-plus-remediation.

Root cause: the escape guard `_looks_like_numbered_item_reference` only matches
digit counts (`\b\d+\b`). The digit sibling `"...give me 3 alert and
recommendation"` escapes correctly and routes to `list_plus_remediation`, but
the spelled-out `"three alert"` does not, because there is no number-word path.
This is the exact class of bug called out in `CLAUDE.md §9` (a followup route
catching a message before the planner/authority).

## Security review (verified against source)

Prior hardening is in place and was confirmed, not assumed:

- **Artifact file resolution** (`artifacts.py::artifact_file` /
  `load_artifact_metadata`): `artifact_id` validated by `^[a-f0-9]{32}$`; storage
  filename validated by `^[a-f0-9]{32}\.(pdf|html)$`; path `.resolve()`d with a
  `root not in path.parents` containment check; per-tenant/per-subject directory
  via `_artifact_dir(principal)` with `_safe()` sanitization. Path traversal and
  cross-tenant access are blocked.
- **Download token** (`security.py`): `create/verify_artifact_download_token`
  HMAC-SHA256 over `SECRET_KEY` with an `artifact_dl.` namespace prefix; binds
  `aid` (rejects a token minted for another artifact), `tenant`, `sub`, `exp`
  (default 5 min). `require_artifact_principal` tries the token then falls back
  to the unchanged JWT/API-key flow — no auth path weakened.
- **Prompt-injection / untrusted-data boundary**: user input runs through
  `guardrails.INJECTION_PATTERNS`. The provider path is a *constrained
  verbalizer* (`controlled_verbalizer.build_verbalizer_prompt`): it only
  rephrases an approved brainmap (`must_say`/`must_not_say`), is told not to add
  findings/counts/scan-IDs/links, and `mask_sensitive_text` is applied to the
  `safe_draft` and snippets. Facts come from deterministic renderers, and
  `answer_validator.validate_contract_answer` re-masks and rejects list answers
  that exceed the payload. So finding/scan text is treated as data, not
  instructions, and invented facts are gated.

### Gap found

**`mask_sensitive_text` did not mask JWTs or AWS access keys.** It covered
emails, `password=`/`token=` assignments, PEM private-key blocks, `Bearer`
tokens, `sk/pk/ghp/glpat/xox` keys, and local user paths — but a **bare JWT**
(`eyJ…`) or **AWS access key ID** (`AKIA…`/`ASIA…`) sitting inside scanned file
content / a finding preview / a report row would pass through unmasked into chat
answers, logs, and audit metadata. The task explicitly requires JWTs/API keys
never leak.

## Conclusions carried into the fix report

1. Extend the followup escape guard to spelled-out plural counts (two..ten),
   mirroring the existing digit path — narrow, no new route.
2. Add JWT and AWS-access-key patterns to `mask_sensitive_text` so all consuming
   surfaces (final answer, verbalizer prompt, audit) redact them.
