# Copilot File Query Intent and UI Fix Analysis

Date: 2026-07-14

## Scope and method

This analysis traces the reported chat regression through the current SENTRO
runtime. Conclusions were verified against source, the persisted scan schema,
and a direct replay of the failing turns with all local model calls forced to
raise `LLMError`. No provider output was used as evidence.

The direct replay reproduced these routes:

- `give me top 5 txt files` -> `general` plus `get_high_risk_assets`
- `why?` -> generic `clarify_previous_response`
- `in system there are any txt files?` -> `general` with no useful evidence answer
- `give me top 5 pdf files` -> `artifact_create`
- `dont give pdf report i need .pdf extension files top 5` -> `artifact_create`
- `nevermind just give top 5 csv files` -> `cancel_current_topic`
- `GIVE TOP 5 CSV FILES!` -> `general` plus `get_high_risk_assets`

## Reports read

The current project root is an Obsidian vault but its report history is a
reduced copy. The adjacent `DSPM_Project-main-backupv1/docs` vault contains 138
report candidates. The newest 20 relevant reports were read newest-first, and
additional overall/evidence/provider reports were read for architectural
context:

1. `ollama_model_keepalive_fix_report.md`
2. `p8_system_quality_security_fix_report.md`
3. `p8_system_quality_security_analysis.md`
4. `copilot_native_pdf_composer_integration_report.md`
5. `copilot_pdf_composer_scoped_reports_fix_report.md`
6. `copilot_artifact_signed_download_fix_report.md`
7. `p7_product_ux_artifact_verbalizer_report.md`
8. `p7_product_ux_artifact_verbalizer_analysis.md`
9. `p6_runtime_consolidation_report.md`
10. `p6_runtime_consolidation_analysis.md`
11. `p5_core_runtime_fix_report.md`
12. `p5_core_runtime_fix_analysis.md`
13. `targeted_runtime_code_debt_report.md`
14. `targeted_runtime_architecture_analysis.md`
15. `model_upgrade_implementation_report.md`
16. `model_upgrade_benchmark_report.md`
17. `dspm_copilot_root_quality_fix_report.md`
18. `dspm_copilot_root_quality_analysis.md`
19. `english_first_real_ui_regression_fix_report.md`
20. `english_first_real_ui_regression_analysis.md`
21. `dspm_ai_copilot_overall_report_en.md`
22. `language_runtime_general_report.md`
23. `provider_health_circuit_breaker_model_status_report.md`
24. `canonical_answer_evidence_contract_report.md`

The reports establish the intended architecture: local-only operation,
tenant-scoped evidence, deterministic factual routes, provider-final exclusion
for DSPM facts, correction state, English-first language resolution, native PDF
Composer routing, and signed artifact downloads. Every finding below was then
checked against the current source and runtime.

## Source files inspected

- `backend/copilot/service.py`
- `backend/copilot/planner.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/route_dispatcher.py`
- `backend/copilot/routing_authority.py`
- `backend/copilot/evidence_sensitivity.py`
- `backend/copilot/correction_controller.py`
- `backend/copilot/correction_detection.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/conversation_state.py`
- `backend/copilot/session_context.py`
- `backend/copilot/state_writer.py`
- `backend/copilot/structured_queries.py`
- `backend/copilot/tools.py`
- `backend/copilot/memory.py`
- `backend/copilot/router.py`
- `backend/copilot/schemas.py`
- `backend/store.py`
- `frontend/copilot.js`
- `frontend/copilot.css`
- `frontend/index.html`
- current `tests/` tree and the relevant Copilot tests in the report vault copy

## Exact backend root causes

### 1. Extension queries fail despite available scan data

The latest persisted scan has 192 file rows. Each row has a canonical
`extension` field alongside `name`, `path`, `risk`, `findings`, and remediation
data. The failure is therefore not missing scan metadata.

`intent_router.route_message` deliberately sends a request containing `file`
but no severity/risk word to the legacy retrieval/provider route. The planner
has no extension entity or file-query task. It consequently chooses `general`
and invokes `get_high_risk_assets` as a broad fallback.

### 2. General `top 5` works but `top 5 txt files` loses TXT

The general short follow-up inherits a finding-list context and reaches
`structured_filter_findings`. The explicit TXT request takes the legacy path.
`get_high_risk_assets(principal, top_n)` has no extension parameter, and
`structured_queries.filter_findings` only supports severity and risk type.
The extension is lost before the evidence layer runs.

### 3. Non-TXT files are returned for TXT scope

The fallback tool sorts the entire latest scan by risk score and never filters
by extension. `_format_file` also omits the stored `extension` field. Returning
`.env`, `.docx`, or `.pdf` rows is the deterministic consequence of the current
tool contract, not a data anomaly.

### 4. Placeholder paths can be invented

The file request is marked as general/provider-final even though it asserts a
DSPM fact. The evidence-sensitivity classifier does not include plain `file` or
extension tokens in `_EVIDENCE_NOUNS`, so the provider-final safety gate can
miss it. A healthy model can therefore fill the requested shape with plausible
but nonexistent paths. With the provider forced down, the same route returned
the empty grounded fallback: `I cannot generate a full explanation until the
model is available.`

### 5. `.pdf files` becomes PDF report generation

Three precedence points overmatch `pdf`:

- `intent_router.py` maps any message containing `pdf` to `report_export`.
- `planner.py` maps any message containing `pdf` to artifact export.
- `conversation_repair.detect_artifact_intent` treats `pdf` as an artifact
  creation term, and the artifact dispatcher outranks complaint/list routes.

None first distinguishes a file noun or extension qualifier from an explicit
`report`, `export`, or `composer` request.

### 6. No-result handling fails

There is no extension-aware tool capable of returning an evidence-backed zero.
The broad search tool raises `NoEvidenceError` for no matches, which the service
turns into a generic fallback. A zero-match extension query must instead be a
successful result containing `count=0`, the requested extension, and scan ID.

### 7. Correction recovery fails

`CorrectionController` models wrong counts, facts, routes, language, and meta
why questions, but it has no file-query frame and its detectors do not recognize
nonexistent-file or extension-scope corrections. Session context stores no
`last_file_query`, so `there are different extension i wanted txt` and `you made
them up` cannot recover a rejected extension, limit, action, or scan result.

### 8. `nevermind` suppresses the new request

`conversation_repair.detect_cancel_topic` returns true when any cancel term is
a substring. `route_dispatcher` gives cancellation priority 90. It does not
inspect meaningful residual text, so `nevermind just give top 5 csv files`
matches cancellation before its actionable suffix can reach normal routing.

### 9. `why?` and `explain` are generic

The response-brainmap assistant-behavior route intercepts these short turns
before the planner. Because the prior file attempt stored neither a typed file
query nor its failure/result, the policy renderer has no actual reason or
evidence result to explain. It can only emit generic simplification text.

### 10. Capability/data-access contradiction

Capability and scan-status routes can correctly observe tenant scan data, but
file requests fall into provider-dependent general routing. The contradiction
is produced by inconsistent routing, not inconsistent authorization or data
availability. A deterministic file route removes that contradiction without
broadening access.

## Evidence and provider findings

- Source of truth: tenant-scoped `scan_reports.report_json` via
  `backend.store.read_scan_report`.
- Extension metadata exists as normalized values such as `.yaml` and `.json`.
- Current tools support severity/risk filtering but not extension filtering.
- Existing path safety intentionally reduces exposed paths to a basename via
  `_safe_display_path`; the new route should preserve that policy.
- Existing provider-final validation is not sufficient when routing supplies an
  unfiltered payload for a different factual question. The safe fix is to make
  file queries deterministic and prevent provider-final from owning facts.
- Provider unavailability is not a valid reason to fail a file query because
  local scan evidence is sufficient.

## Exact frontend root causes

### Notification dismiss

`loadInsights()` renders each insight as one button. The backend already exposes
`POST /api/v1/copilot/insights/{id}/dismiss`, but the UI never calls it and has
no distinct close target. Consequently every click invokes the insight action
and sends its query into Copilot.

### Edit message

The edit icon only copies `dataset.raw` into the global composer. Submitting
calls `ask(text)`, which always appends a new user article before sending
`POST /chat`. The original DOM bubble, JSONL conversation memory, session
context, and downstream responses are untouched. The backend exposes read-only
conversation history and has no truncate/replace operation.

## Alternative hypotheses considered

- **The latest scan has no extension metadata.** Rejected by direct inspection
  of the latest 192-row report; every sampled row includes `extension`.
- **TXT files are absent, so the generic fallback is correct.** Rejected as an
  explanation of the route: even a true zero must be computed and stated from
  evidence. The current runtime never performs that filter.
- **Viewer authorization strips extensions.** Rejected: role filtering trims
  sensitive detail/source counts but no extension-aware payload exists to strip.
- **The PDF Composer itself is broken.** Rejected: explicit report requests use
  the intended signed Composer/artifact flow. The defect is intent precedence
  for `.pdf` file nouns.
- **Provider downtime causes the entire problem.** Rejected: forcing the
  provider down makes the routing defect visible, but a healthy provider is
  more dangerous because it can fabricate paths. Deterministic evidence is the
  required route in both states.
- **Notification persistence is missing server-side.** Rejected: the insight
  store and dismiss endpoint already persist dismissal. The missing part is UI
  event separation and same-session suppression.
- **Edit is only a visual duplication.** Rejected: the frontend sends a second
  chat request and backend memory appends both turns, so persisted context is
  duplicated too.

## Chosen design

1. Add a focused `file_queries.py` concept with a typed `FileQueryIntent` for
   list, count, existence, extension-summary, limit, extension, severity, sort,
   correction, and explanation modes.
2. Add one tool-layer query that reads the authorized tenant's latest scan,
   filters by canonical extension before sorting/limiting, returns successful
   zero-result payloads, and exposes only existing safe metadata.
3. Execute the deterministic file route before artifact/cancel/provider routes,
   persist a sanitized `last_file_query` frame, and render without provider
   final. Explicit report/export/composer wording remains artifact behavior.
4. Make cancellation residual-aware so cancellation wins only when no new
   actionable request remains.
5. Reuse the existing insight dismiss API with separate body and close buttons,
   `stopPropagation`, and session-local dismissed IDs.
6. Add an authenticated conversation-turn replacement endpoint. It truncates
   the JSONL history at the edited user turn, clears stale derived session
   context, and regenerates from that point. The UI edits the original bubble
   inline and removes downstream bubbles before calling the endpoint.

## Test and implementation plan

1. Add parser/tool/service tests covering TXT/PDF/CSV, zero results, limits,
   severity, provider-down behavior, corrections, meta why, cancel-plus-request,
   and preservation of general top-risk behavior.
2. Run the focused suite and confirm failures are caused by the missing file
   query route.
3. Implement the typed parser, evidence query, renderer, and service integration;
   rerun focused backend tests to green.
4. Add memory/API tests for truncation/replacement and frontend contract tests
   for dismiss, body action, inline editing, downstream removal, and copy.
5. Run the UI-focused tests and confirm the pre-change failures.
6. Implement the backend replacement contract and frontend behavior; rerun the
   focused UI tests to green.
7. Run `python -m compileall backend`, `python -m unittest discover tests`, and
   any available frontend syntax/build checks.
8. Write the requested fix report with exact results and remaining risks.

## Risks

- Resetting derived session context during an edit intentionally drops selected
  finding/task-frame state after the edit point; subsequent state is rebuilt by
  the regenerated turn. This is safer than retaining stale state.
- Filename-only display preserves current viewer safety but may not distinguish
  duplicate basenames. Source/share and scan ID provide additional evidence
  without exposing full local paths.
- Heuristic natural-language parsing cannot enumerate every future file type.
  The parser should accept safe dotted extensions and a broad known-extension
  vocabulary while requiring file/query context for bare tokens.
- The current project copy has a reduced test tree compared with the report
  vault. New focused tests must be self-contained, and full discovery results
  must be reported for the tests actually present in this workspace.
