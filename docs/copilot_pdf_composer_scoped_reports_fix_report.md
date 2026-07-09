# Copilot scoped PDF Composer report fix

Branch: `copilotv2` (main untouched, nothing pushed).

## Reports read

- `docs/copilot_artifact_signed_download_fix_report.md` — the `dl_token`
  signed-download flow (must be preserved).
- `docs/p7_product_ux_artifact_verbalizer_report.md` — relative auth-safe
  artifact links, `detect_reports_feature_request` routing to the dashboard
  Reports tab, artifact link intercept in `frontend/app.js`.
- `docs/p6_runtime_consolidation_report.md`, `docs/p5_core_runtime_fix_report.md`
  — route dispatcher priorities and repair-route ordering.
- `docs/targeted_runtime_architecture_analysis.md`,
  `docs/targeted_runtime_code_debt_report.md` — module map / debt context.
- `docs/dspm_ai_copilot_overall_report_en.md` — overall Copilot behavior model.

All findings were re-verified against source, not taken from the reports.

## Root cause

1. **Copilot PDF was a separate flat text scan-summary.**
   `artifacts.py::_report_body` / `_render_html` produced a plain-text blob
   (`Scan summary:` + severity counts + last-shown items). It had nothing to do
   with the dashboard **PDF Composer**, which builds a sectioned "DSPM
   Assessment Report" (`frontend/app.js::buildReportModel` /
   `buildExecutiveReportHtml`) entirely client-side and prints it via the
   browser. There is **no** server-side Composer renderer, so the Copilot could
   not literally call it.

2. **Scope was only a single severity and only affected a list, not the model.**
   The prior fix threaded a single `filter_severity` into a plain-text list but
   could not express CRITICAL+HIGH or a single finding, and the rest of the
   "report" was still the unfiltered summary.

3. **Correction turns reused the same artifact.** `detect_artifact_intent`
   returned `ARTIFACT_LINK` (reuse) whenever an artifact existed and the message
   contained a link word. "why u sending same pdf link?" contains `link`, so it
   reused the same artifact — the exact "same pdf" complaint loop. There was no
   detection of a *scope change* or of a "same pdf" correction.

## Files changed

```
backend/copilot/report_model.py         NEW — Composer-aligned, scoped report data
                                        model (executive summary, risk posture,
                                        risk distribution, detection signals,
                                        recommended remediation plan, scan
                                        comparison, priority file queue, full
                                        evidence register) built from the persisted
                                        scan report; reuses posture.compute_posture_score
                                        and remediation_policy for type-aware steps.
backend/copilot/artifacts.py            _report_body/_render_html replaced by
                                        _report_pdf_body (sectioned) and
                                        _render_report_html (Composer-style HTML);
                                        create_report_artifact now takes a `scope`
                                        (full | severity[] | finding), records it in
                                        metadata, and scopes filename/title.
backend/copilot/conversation_repair.py  multi-severity + single-finding scope parsing
                                        (requested_report_scope / resolve_report_scope),
                                        detect_same_pdf_complaint, scope-change detection
                                        in detect_artifact_intent, last_artifact_scope
                                        session field, scope-aware answer/session render.
backend/copilot/service.py              artifact create/link/skill/plan branches pass
                                        the resolved scope into create_report_artifact
                                        and render/store it.
tests/test_copilot_pdf_composer_scoped_reports.py  NEW — 9 focused tests.
docs/copilot_pdf_composer_scoped_reports_fix_report.md  NEW — this report.
```

## How the Copilot now uses the dashboard PDF/report system

The dashboard Composer is client-side only, so the fix reproduces the **same
underlying report model** on the backend (`report_model.build_report_model`)
with the identical section set the Composer renders:

```
DSPM Assessment Report → Executive summary → Risk posture → Risk distribution →
Detection signals → Recommended remediation plan → Scan comparison →
Priority file queue → Full evidence register
```

The HTML artifact renders those sections as a real Composer-style HTML report,
and the PDF renders the same sections as sectioned text (not a flat summary).
Posture is computed with the same `compute_posture_score` used across the app;
remediation steps come from the shared `remediation_policy` (type-aware, never
"rotate" unless a credential type is present). Scan comparison uses the previous
persisted scan summary via `read_scan_history`.

## How scoped severity reports work

`requested_report_scope` parses every severity named in the message in
canonical order:

- "medium alerts report" → `severity ["MEDIUM"]`
- "only high alerts pdf" → `severity ["HIGH"]`
- "critical and high summary pdf" → `severity ["CRITICAL","HIGH"]`

`report_model` filters the scan files to that severity set before building the
distribution, detection signals, remediation plan, priority queue, and evidence
register. Whole-scan posture is still shown (it is a scan-level metric) but the
file-level sections are genuinely scoped. A MEDIUM report contains only MEDIUM
files; a CRITICAL+HIGH report contains only those two levels.

## How single-finding reports work

When the message uses single-finding wording ("PDF for this finding", "report
for one alert", "bu tapıntı") **and** a finding is currently selected in session
(`current_item` / `last_item`), the scope becomes `finding` with the selected
file's name. `report_model` matches that file by name/path/id and builds the
report around only that item. Without a selected finding, it safely falls back
to a severity/full scope (never invents a target).

## How correction turns are handled

- `detect_same_pdf_complaint` recognizes "its same pdf", "why u sending same pdf
  link", "eyni pdf/link", etc. On an existing artifact this forces
  `ARTIFACT_CREATE` (a fresh, distinct artifact), overriding the link-reuse path.
- `resolve_report_scope` keeps the **previously requested scope** for bare
  corrections ("its same pdf", "i need only medium alerts pdf", "its about scan
  summary"), so the regenerated report stays MEDIUM instead of silently
  reverting to a full summary.
- A message that names a **different** scope than the cached artifact forces a
  new correctly-scoped artifact (`scope_changed` in `detect_artifact_intent`),
  even when it also contains link words.

Route priority is respected: the artifact route (88) sits above
`wrong_route_complaint` (82) and `count_conflict/why_previous` (84), so "why u
sending same pdf link?" reaches the artifact regeneration branch.

## Download / auth behavior

Unchanged and preserved. `create_report_artifact` still mints a per-artifact
`dl_token` (`create_artifact_download_token`) and returns the
`/api/v1/copilot/artifacts/{id}?dl_token=...` URL. Answers are single-sourced
through `conversation_repair.absolute_artifact_url`, so every report link is the
same auth-safe, tokenized, non-truncated shape — no `/dashboard#` fallback, no
raw `127.0.0.1` link. The signed-download endpoint and JWT fallback are
untouched.

## Tests added / updated

`tests/test_copilot_pdf_composer_scoped_reports.py` (9 tests):

1. MEDIUM-only report excludes HIGH/LOW files.
2. HIGH-only report scope.
3. CRITICAL+HIGH combined report scope.
4. Single-finding report scoped to that item.
5. Report uses Composer structure (all sections present in HTML + PDF; old
   "Scan summary:" flat body gone).
6. Report link is auth-safe (`dl_token` shape) and not truncated.
7. "its same pdf" correction regenerates a distinct artifact, preserves MEDIUM.
8. "i need only medium alerts pdf" clarification → new MEDIUM artifact.
9. Golden replay of the real broken transcript — distinct, MEDIUM-scoped,
   auth-safe links across all four turns; no artifact resent.

## Commands run

```
python -m compileall backend
python -m unittest tests.test_copilot_pdf_composer_scoped_reports -v
python -m unittest tests.test_copilot_artifact_signed_download -v
python -m unittest tests.test_current_pdf_artifact_ux -v
python -m unittest discover tests
```

## Full test result

- New scoped-report suite: 9/9 OK.
- Artifact + golden + product-UX + dispatcher + service + mvp bundle
  (281 tests): OK.
- `python -m unittest discover tests`, run 1: **Ran 1063 tests — OK**
  (exit code 0), zero failures.
- `python -m unittest discover tests`, run 2 (after a one-line cosmetic edit to
  `_artifact_answer`): 1063 tests, **2 failures**, both inside the single
  `test_golden_real_conversations.test_pdf_artifact_link_ux_transcript` — the
  known, pre-existing **capability-verbalizer capitalization flake**
  (`controlled_verbalizer.py:713` emits "Tapıntı sayı…" while the turn expects
  lowercase "tapıntı"), which cascades to the later artifact-id assertion in the
  same shared conversation. This is documented in
  `docs/p7_product_ux_artifact_verbalizer_report.md` as order-dependent and
  independent of these changes:
  - it passes in isolation
    (`python -m unittest tests.test_golden_real_conversations.GoldenRealConversationTests.test_pdf_artifact_link_ux_transcript` → OK),
  - it passes grouped with the artifact suites
    (`test_copilot_pdf_composer_scoped_reports` + `test_current_pdf_artifact_ux`
    + `test_golden_real_conversations` → 22 OK),
  - and run 1 (identical code minus a cosmetic answer-string line) was fully
    green.
  The flake is in the capability renderer, which this fix does not modify; the
  scoped-report changes are confined to artifacts / report_model /
  conversation_repair / the service artifact branches.

## Remaining risks

- The Composer's rich SVG charts (donut, risk bars, trend, folder heatmap) are
  dashboard/browser-only; the Copilot report reproduces the same sections and
  data model but as static HTML/PDF, not interactive SVG. This is the honest
  limit of a server-side artifact (no browser to print).
- Single-finding scope requires a previously selected finding in session; if
  none is selected, the request falls back to severity/full scope by design.
- Live-Ollama behavior not re-verified end-to-end (tests mock the provider).
```
