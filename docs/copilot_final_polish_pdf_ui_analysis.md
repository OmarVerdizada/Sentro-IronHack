# Copilot Final Polish and PDF UI Analysis

Date: 2026-07-14

## Scope and method

This pass traces the remaining Copilot message-action and PDF-output problems
through the current frontend and backend. Findings were verified against the
active source tree, the current report model, the artifact download route, and
the native dashboard PDF Composer implementation. No provider output is used
for report facts or file evidence.

The path named in the request without `AI/Lastdspm` is not present on this
machine. The active maintained workspace is the existing Obsidian project at
`AI/Lastdspm/Sentro-IronHack-main`, which contains the previous file-query/UI
fix and is the source inspected here.

## Reports read

The current workspace contains a reduced report set. The adjacent historical
docs vault contains 138 report candidates. The newest relevant reports were
reviewed in modified-time order, with these reports mandatory for this pass:

1. `docs/copilot_file_query_intent_ui_fix_report.md`
2. `docs/copilot_file_query_intent_ui_fix_analysis.md`
3. `copilot_native_pdf_composer_integration_report.md`
4. `copilot_pdf_composer_scoped_reports_fix_report.md`
5. `copilot_artifact_signed_download_fix_report.md`
6. `p8_system_quality_security_fix_report.md`
7. `p8_system_quality_security_analysis.md`
8. `p7_product_ux_artifact_verbalizer_report.md`
9. `p7_product_ux_artifact_verbalizer_analysis.md`
10. `p6_runtime_consolidation_report.md`
11. `p6_runtime_consolidation_analysis.md`
12. `p5_core_runtime_fix_report.md`
13. `p5_core_runtime_fix_analysis.md`
14. `targeted_runtime_code_debt_report.md`
15. `targeted_runtime_architecture_analysis.md`
16. `dspm_copilot_root_quality_fix_report.md`
17. `dspm_copilot_root_quality_analysis.md`
18. `english_first_real_ui_regression_fix_report.md`
19. `english_first_real_ui_regression_analysis.md`
20. `dspm_ai_copilot_overall_report_en.md`

`MVP_RELEASE_NOTES.md` is not present in either the active docs directory or
the adjacent report vault.

The reports establish the intended architecture: evidence-first deterministic
report data, a native browser Composer for dashboard exports, scoped report
models, tenant/user-isolated artifacts, and signed download tokens. Those
claims were checked against the current source rather than accepted as runtime
proof.

## Source files inspected

- `frontend/copilot.js`
- `frontend/copilot.css`
- `frontend/index.html`
- `frontend/styles.css`
- `frontend/app.js` (`exportPdf`, `buildReportModel`,
  `buildExecutiveReportHtml`)
- `backend/copilot/artifacts.py`
- `backend/copilot/report_model.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/service.py`
- `backend/copilot/router.py`
- `backend/copilot/schemas.py`
- `backend/security.py`
- `backend/store.py`
- current Copilot UI, file-query, artifact, and report tests

## Why assistant footer/action text is visible or clipped

The message response path writes `tools_used` directly into `#copilot-meta`:

`Grounded response - get_high_risk_assets`

That element is a separate grid row between the scrollable message list and
the composer. It is not part of the assistant bubble and exposes an internal
tool identifier as user-facing text. Its small type, left offset, minimal
height, and placement immediately above the composer make it look like a
clipped assistant footer.

The message viewport has only 12 pixels of bottom padding. Although the popup
uses grid rows rather than an intentional overlay, the final bubble/action row
has insufficient visual clearance from the metadata/composer rows, especially
at small viewport heights and when message actions become visible.

Report links have a second rendering defect. The backend emits Markdown link
syntax such as `[dspm_report.pdf](/api/...?... )`, but `renderAnswer` does not
parse Markdown links. It only searches for a raw artifact URL after escaping
the answer. The result can display Markdown punctuation and a generated link
label as broken text instead of one coherent action.

## Why assistant copy is missing

`MESSAGE_ACTIONS_HTML` is inserted only when `role === "user"`. Assistant
messages therefore receive no action row. In addition, `dataset.raw` is stored
only for user messages, while the existing copy handler reads that dataset.
Adding the same button markup alone would copy an empty string.

Assistant copy must use the rendered `.copilot-message-body` text so it copies
what the user can see, including visible report-action labels, while excluding
the external metadata row, tool names, HTML, and internal response fields.
User copy/edit can continue using its original raw message value.

## Where the native PDF Composer lives

The native dashboard implementation is in `frontend/app.js`:

- `buildReportModel()` builds the current browser-side report data.
- `buildExecutiveReportHtml("pdf")` renders the rich Composer layout.
- `exportPdf()` opens that HTML in a popup and uses `window.print()`.

Its structure includes a branded cover, executive/status cards, severity KPI
cards, risk-distribution and signal visuals, action cards, scan comparison,
priority queue, and optional full register.

The Copilot backend already mirrors the essential data contract through
`backend/copilot/report_model.py`. That model applies full, severity,
multi-severity, or single-finding scope before building distribution, signals,
remediation, queues, and the evidence register.

## Why the Copilot PDF differs from the native dashboard report

`backend/copilot/artifacts.py` explicitly writes the downloadable PDF through
`_write_simple_pdf`. It creates a single page, one Helvetica font, and one text
stream. It wraps the sectioned body into lines, retains at most 90 lines, and
replaces the last line with a truncation notice. There are no cards, colors,
bars, tables, page headers, page numbers, or multi-page evidence layout.

The companion HTML artifact is structured and styled, but the primary
`download_url` serves the plain PDF. The result is therefore text-like even
though `report_model` and `_render_report_html` contain structured content.

## Feasibility of exact native-template reuse

Exact reuse is not feasible within this pass without violating constraints:

- the native Composer is browser JavaScript tied to global `latestFiles`,
  `latestReport`, DOM helpers, and `window.print()`;
- the backend artifact flow has no browser runtime and must create a stored PDF
  before returning the signed URL;
- the active Copilot frontend has no `composer_action` response contract that
  can inject a scoped backend model into the native Composer;
- adding Chromium, WeasyPrint, wkhtmltopdf, or another HTML-to-PDF engine would
  be a heavy new dependency;
- routing only to the browser Composer would leave the signed downloadable PDF
  plain and would not preserve the server-resolved scope reliably.

The reusable source of truth is therefore the existing report model and the
native Composer's visual system, not the browser print function itself.

## Chosen fix approach

### Message UI

1. Replace internal tool-name status with a stable, user-facing grounded-state
   message. Do not render `tools_used` in visible UI.
2. Render signed artifact Markdown links as a styled action inside the
   assistant bubble. Keep the same signed URL and existing auth behavior.
3. Give assistant messages a copy-only action row. Copy rendered body text;
   keep user copy/edit behavior unchanged.
4. Increase scroll bottom padding/scroll margin so the newest message and its
   actions remain clear of the metadata and composer rows.

### PDF output

1. Keep `build_report_model` as the only report-data source.
2. Replace the text-only writer with a small dependency-free vector PDF
   renderer in a focused module.
3. Mirror the native visual hierarchy with a cover/header, executive and risk
   cards, severity bars, detection signals, remediation plan, comparison,
   priority queue, and paginated evidence register.
4. Generate multiple pages as needed instead of truncating at 90 lines.
5. Preserve `create_report_artifact`, per-tenant storage, artifact IDs,
   download-token creation, and route authorization unchanged.

## Test strategy

- Add frontend contract tests for assistant copy, visible-body copy source,
  preserved user actions, hidden tool labels, proper report-action anchors,
  and message bottom spacing.
- Add backend tests that inspect a real generated PDF for multiple visual
  drawing operations, required section text, multiple pages when needed, and
  scope-specific rows for MEDIUM, CRITICAL + HIGH, and one finding.
- Re-run the existing signed-download endpoint tests if present; otherwise add
  a focused authenticated/tokenized artifact access check using the current
  route contract.
- Render a generated PDF to images when Poppler is available and inspect the
  pages for clipping, overlap, hierarchy, and table legibility.

## Risks

- A dependency-free PDF renderer cannot execute the native HTML/CSS/SVG
  Composer byte-for-byte. It can reuse the same model, hierarchy, palette, and
  information architecture, but it is a static server-side rendering.
- Standard built-in PDF fonts do not cover every Unicode character. The
  current transliteration policy must remain bounded and explicit to prevent
  corrupted glyphs without bundling a font dependency.
- Large evidence registers require deterministic pagination and bounded cell
  text. Tests and rendered-page inspection are required to prevent clipping.
- Assistant copy intentionally copies visible action labels rather than hidden
  signed URLs because the requirement is visible answer text only.
