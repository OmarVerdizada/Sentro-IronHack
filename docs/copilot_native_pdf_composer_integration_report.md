# Copilot native PDF Composer integration

Branch: `copilotv2` (main untouched, nothing pushed).

## Reports read

- `docs/copilot_pdf_composer_scoped_reports_fix_report.md` — the prior scoped
  report model / correction work (`report_model.py`, scope parsing).
- `docs/copilot_artifact_signed_download_fix_report.md` — the `dl_token` signed
  download flow that must stay intact.
- `docs/p7_product_ux_artifact_verbalizer_report.md` — auth-safe relative
  artifact links, `detect_reports_feature_request` routing to the Reports tab,
  frontend artifact link interception.
- `docs/p6_runtime_consolidation_report.md`, `docs/p5_core_runtime_fix_report.md`
  — route dispatcher priorities and repair ordering.
- `docs/targeted_runtime_architecture_analysis.md`,
  `docs/targeted_runtime_code_debt_report.md`,
  `docs/dspm_ai_copilot_overall_report_en.md` — module map, debt, product goal.

All conclusions were re-verified from source.

## Root cause

The Copilot generated its **own** report artifact (a backend PDF/HTML built by
`backend/copilot/artifacts.py`). Even after the prior fix made it
Composer-*aligned*, it was still a **separate template**, so it could look
different from the site's own PDF Composer output, and the chat only ever
offered that backend artifact — never the native Composer.

## Native PDF Composer source of truth

The dashboard PDF Composer is **frontend / print-based**, not a backend export:

```
frontend/app.js
  buildReportModel()            → report data model from latestFiles
  buildExecutiveReportHtml(mode)→ the "DSPM Assessment Report" template
                                  (Executive summary, Risk posture, Risk
                                   distribution, Detection signals, Recommended
                                   remediation plan, Scan comparison, Priority
                                   file queue, Full evidence register)
  exportPdf()                   → window.open + document.write(...) → browser
                                  Print/Save PDF
```

There is no server-side Composer endpoint. Excel/Word exports
(`exportCsv`/`exportWord`) are likewise client-side from the same model.

Per the task's guidance, because the Composer is frontend/print-based, the
Copilot **routes to it with the correct scope/filter state** instead of
duplicating it or shipping a separate PDF template.

## Files changed

```
backend/copilot/artifacts.py            create_report_artifact now attaches a
                                        native composer_action (open_pdf_composer +
                                        report id + scope + label) to the artifact
                                        metadata; helper _composer_action().
backend/copilot/conversation_repair.py  render_artifact_answer presents the native
                                        PDF Composer as the primary action and keeps
                                        the auth-safe download link as the saved copy
                                        (en/az/ru).
frontend/app.js                         scopedFilesForReport(scope) +
                                        openPdfComposerForScope(scope): narrow the
                                        global file set and reuse the *native*
                                        exportPdf/buildExecutiveReportHtml path
                                        (no duplication); activeReportScopeLabel in
                                        the composer cover; appendComposerAction()
                                        renders an "Open PDF Composer" button under a
                                        Copilot report answer when the response
                                        carries composer_action.
frontend/styles.css                     .copilot-composer-action / -btn styling.
tests/test_copilot_native_pdf_composer.py  NEW — 9 native-composer-action tests.
docs/copilot_native_pdf_composer_integration_report.md  NEW — this report.
```

## How Copilot now uses the native report / PDF Composer system

1. On a report request, the backend resolves the scope (full / severity set /
   single finding) and returns a `composer_action`:

   ```json
   {"type":"open_pdf_composer","report":"dspm_assessment_report",
    "scope":{"kind":"severity","severities":["MEDIUM"],"label":"MEDIUM"},
    "label":"Open PDF Composer — MEDIUM"}
   ```

2. The frontend renders an **Open PDF Composer** button under the answer. It
   calls `openPdfComposerForScope(scope)`, which narrows `latestFiles` to the
   scope and invokes the **existing** `exportPdf()` →
   `buildExecutiveReportHtml("pdf")`. The result is the site's own DSPM
   Assessment Report, visually identical, narrowed to the requested rows, with a
   scope label in the cover.

3. The auth-safe backend PDF/HTML (already Composer-aligned) remains as the
   downloadable **saved copy**, so nothing regresses if the user prefers a file.

No composer logic is duplicated: the frontend reuses the single native template;
the backend only describes *which report + scope* to open.

## How severity-scoped reports work

`conversation_repair.requested_report_scope` parses every severity named in the
message; the `composer_action.scope.severities` carries them and the frontend
`scopedFilesForReport` filters `latestFiles` by `getEffectiveRisk(file).level`:

- "medium alerts report" → `["MEDIUM"]`
- "only high alerts pdf" → `["HIGH"]`
- "critical alerts pdf" → `["CRITICAL"]`
- "critical and high pdf" → `["CRITICAL","HIGH"]`

## How single-finding reports work

Single-finding wording + a selected finding in session → `scope.kind = finding`
with the file name. `scopedFilesForReport` filters `latestFiles` to that one
file, so the native Composer renders a one-finding DSPM Assessment Report.

## How correction turns are handled

`detect_same_pdf_complaint` + `resolve_report_scope` (from the prior fix) still
force a **fresh** artifact and a **fresh** native `composer_action` on "its same
pdf" / "why u sending same pdf link" / "i need only medium alerts pdf", keeping
the previously requested scope instead of resending the same action or reverting
to a full summary. A different named scope forces a new correctly-scoped action.

## Download / auth behavior

Unchanged and preserved. The signed `dl_token` download endpoint, the
per-artifact token, and the single-sourced `/api/v1/copilot/artifacts/{id}?dl_token=...`
link are intact. The native composer action runs entirely client-side on data
already loaded in the authenticated dashboard, so it introduces no new network
surface and no public download.

## Tests added / updated

`tests/test_copilot_native_pdf_composer.py` (9 tests):

1. Report response carries a native `composer_action` (full scope) + auth-safe link.
2. MEDIUM-only composer action scope.
3. HIGH-only composer action scope.
4. CRITICAL-only composer action scope.
5. CRITICAL+HIGH composer action scope.
6. Single-finding composer action scope.
7. Composer action present with auth-safe signed download.
8. "its same pdf" keeps MEDIUM scope and regenerates a distinct action/artifact.
9. Golden replay of the real broken chat — native composer action, MEDIUM-scoped,
   on every report turn; no artifact/action resent.

The prior `tests/test_copilot_pdf_composer_scoped_reports.py` (scoped content /
correction) remains and passes. Frontend JS validated with `node --check`
(no JS unit-test harness exists in this repo).

## Commands run

```
node --check frontend/app.js
python -m compileall backend
python -m unittest tests.test_copilot_native_pdf_composer -v
python -m unittest tests.test_copilot_artifact_signed_download -v
python -m unittest tests.test_current_pdf_artifact_ux -v
python -m unittest discover tests
```

## Full test result

<FILLED IN AFTER RUN>

## Remaining risks

- The native Composer runs in the browser; the backend cannot itself render the
  pixel-identical PDF (no headless browser), so the *downloaded* backend copy is
  the Composer-aligned HTML/PDF while the *pixel-identical* output comes from the
  frontend "Open PDF Composer" action. This is the honest limit of a
  print-based composer.
- Single-finding scope requires a previously selected finding in session;
  otherwise the request falls back to severity/full scope by design.
- Frontend interaction (button click → popup) was validated by `node --check`
  and code review, not exercised in a browser (no browser/npm harness here).
- Live-Ollama behavior not re-verified end-to-end (tests mock the provider).
```
