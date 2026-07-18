# Copilot Final Polish and PDF UI Fix Report

Date: 2026-07-14

## Outcome

The remaining Copilot presentation defects are fixed without changing evidence
routing, provider policy, tenant isolation, or artifact authentication.

Assistant responses now have copy actions, report links render as functional
controls inside the message bubble, internal tool identifiers are no longer
shown in the footer, and the message viewport keeps clearance above the
composer. Copilot PDF artifacts now use a multi-page visual renderer driven by
the existing scoped report model instead of the removed one-page text writer.

## Files changed

- `frontend/copilot.js`
- `frontend/copilot.css`
- `frontend/index.html`
- `backend/copilot/report_pdf.py` (new)
- `backend/copilot/artifacts.py`
- `tests/test_copilot_chat_ui_contract.py`
- `tests/test_copilot_visual_pdf_report.py` (new)
- `docs/copilot_final_polish_pdf_ui_analysis.md` (new)
- `docs/copilot_final_polish_pdf_ui_fix_report.md` (new)

## Assistant footer and action polish

The UI no longer renders `tools_used` or internal identifiers such as
`get_high_risk_assets` in `#copilot-meta`. Completed responses show the stable
user-facing status `Grounded in authorized scan evidence`.

The backend's signed Markdown artifact link is now parsed before normal inline
formatting and rendered as a styled `Download report` control inside the
assistant bubble. Raw Markdown punctuation and raw artifact URLs are not shown
as an external footer. The control retains the exact signed, same-origin URL
created by the backend.

Message actions are positioned inside the visual bubble area. The scrollable
message region now has 32 pixels of bottom padding and matching
`scroll-padding-bottom`, so the last response and action row have clearance
from the status and composer rows.

The dashboard asset versions were advanced to `copilot.css?v=9` and
`copilot.js?v=6` so existing browsers do not retain the pre-fix assets.

## Assistant copy

Assistant and assistant-error messages receive a copy-only action. User
messages retain edit and copy.

Copy behavior is role-aware:

- user copy returns the original user message text;
- assistant copy returns only `.copilot-message-body.innerText` (with a safe
  `textContent` fallback).

This excludes `#copilot-meta`, tool names, route metadata, raw HTML, response
tokens, and backend fields. For report answers it copies the visible answer and
visible `Download report` label, not the hidden signed URL. Clipboard fallback
behavior remains unchanged.

## PDF report template

`backend/copilot/report_pdf.py` is a focused dependency-free renderer. It uses
the existing `build_report_model` output and the dashboard Composer's landscape
hierarchy and palette:

- branded report header and scope metadata
- executive summary card
- posture score and severity KPI cards
- risk-distribution bars
- detection-signal bars
- remediation action cards
- scan comparison table
- priority file queue
- paginated full evidence register
- repeated page header, scope footer, and page number

The renderer uses PDF vector/text operators, regular and bold fonts, colors,
cards, bars, table cells, and deterministic pagination. The obsolete
single-page `_write_simple_pdf` implementation and `_report_pdf_body` path were
removed. The primary PDF download can no longer fall back to the old 90-line
text artifact.

The existing Composer-aligned HTML artifact remains available through the
authenticated `format=html` route.

## Native Composer reuse decision

Exact `buildExecutiveReportHtml`/`window.print()` reuse is not feasible for a
stored backend artifact without adding a browser or HTML-to-PDF dependency.
The native implementation depends on browser globals and current dashboard
state, while the backend must resolve scope and create the signed artifact
before returning the response.

The fix therefore reuses the actual safe shared boundary: `report_model`. The
server renderer follows the native Composer's information architecture and
visual language while remaining deterministic, local, dependency-free, and
scope-aware.

## Scoped report behavior

Scopes continue to be resolved before rendering:

- full scan
- one severity, including MEDIUM, HIGH, or CRITICAL
- combined severities, including CRITICAL + HIGH
- one selected finding/file

Distribution, detection signals, remediation, priority queue, and evidence
register are built only from matching rows. Tests verify that MEDIUM output
contains MEDIUM filenames and excludes CRITICAL/HIGH/LOW filenames; combined
output contains only CRITICAL/HIGH; single-finding output contains only the
selected filename.

A real default-tenant full report with 192 rows generated 26 pages. All 192
evidence rows were included and metadata reported `truncated: false`.

## Artifact and download behavior

Unchanged security boundaries were retained:

- tenant and subject-specific artifact directory
- 32-character artifact IDs and storage filename validation
- resolved-path containment check
- signed `dl_token` bound to artifact, tenant, subject, role, and expiry
- existing JWT/API-key fallback in `require_artifact_principal`

The new signed-download regression test extracts the real generated token,
verifies its principal and tenant, and resolves the stored PDF through
`artifact_file`.

## Tests added and updated

Frontend contract coverage verifies:

- assistant copy-only action exists
- assistant copy reads rendered body text
- user copy/edit remains present
- visible status does not join or expose tool names
- report links use a functional styled control
- message scroll padding clears the composer
- dashboard references the new asset versions
- prior notification and inline-edit contracts remain intact

PDF coverage verifies:

- visual rectangle and color drawing operators
- regular and bold font resources
- multi-page output and no truncation notice
- all required Composer sections
- every rectangle and text origin stays inside landscape page bounds
- MEDIUM-only, CRITICAL + HIGH, and single-finding scope isolation
- signed token resolution of the generated artifact

## Commands run and full results

- `python -m compileall backend`
  - exit code 0
- `python -m unittest tests.test_copilot_chat_ui_contract tests.test_copilot_visual_pdf_report`
  - `Ran 20 tests`
  - `OK`
- `python -m unittest discover tests`
  - exit code 0
  - `Ran 236 tests in 21.062s`
  - `OK (skipped=1)`
- `node --check frontend/copilot.js`
  - exit code 0

The primary dashboard frontend has no dedicated package test/build command.
The JavaScript received a Node syntax check and its relevant behavior is
covered by the existing lightweight frontend contract suite.

## PDF rendering verification

A latest-scan sample was generated successfully with:

- renderer: `visual_composer`
- page count: 26
- evidence rows: 192 of 192
- truncation: false

Automated geometry checks verify every rectangle and text origin remains
inside the 842 x 595 landscape page. Poppler and Python PDF render packages are
not installed in this environment. Headless Chrome loaded its dark PDF viewer
surface but did not expose rendered page pixels, so no claim of completed
page-image inspection is made.

## Manual verification steps

1. Open `http://127.0.0.1:8000/dashboard`, sign in, and open SENTRO Copilot.
2. Send a normal scan question and hover/focus the assistant bubble. Confirm a
   copy control is visible inside the bubble and copies only the displayed
   answer.
3. Confirm the status above the composer says only that the answer is grounded;
   no tool or route names should appear.
4. Generate a PDF report. Confirm the answer shows one styled `Download report`
   control inside the bubble and that it downloads through the signed URL.
5. Open the PDF and inspect the summary, response-plan, and evidence pages for
   cards, bars, table alignment, page numbers, clipping, and readable text.
6. Generate MEDIUM-only, CRITICAL + HIGH, and single-finding reports. Confirm
   each evidence register contains only the requested rows.
7. Copy a report answer and confirm no raw URL, HTML, tool name, or route
   metadata is placed on the clipboard.
8. Re-test user copy and inline edit/save/cancel behavior.

## Remaining risks

- The dependency-free server renderer cannot execute the native browser
  Composer's CSS/SVG code byte-for-byte. It shares the evidence model,
  hierarchy, palette, and scoped content but is a static vector PDF.
- Built-in PDF fonts require bounded transliteration for non-Latin-1 glyphs.
  Bundling a Unicode font was intentionally avoided to prevent a new asset or
  dependency surface.
- Automated page geometry is verified, but final visual page-image review must
  be completed manually because no local PDF rasterizer is installed.
- Copy intentionally omits hidden signed URLs and copies the visible report
  action label, as required by the visible-answer-only contract.
