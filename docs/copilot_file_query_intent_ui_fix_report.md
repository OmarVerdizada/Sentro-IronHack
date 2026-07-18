# Copilot File Query Intent and UI Fix Report

Date: 2026-07-14

## Outcome

The Copilot now treats extension-scoped file questions as deterministic DSPM
evidence queries. The route reads the authorized tenant's latest scan, applies
the extension and severity filters before sorting and limiting, and renders the
result without provider-final. Explicit PDF report/export/composer requests
continue to use the existing artifact flow.

The notification UI now separates action and dismissal clicks. User-message
editing now occurs in the original bubble, truncates stale history at the
edited turn, clears derived session state, and regenerates the assistant answer
from that point instead of appending a second user request.

## Files changed

- `backend/copilot/file_queries.py` (new)
- `backend/copilot/tools.py`
- `backend/copilot/service.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/evidence_sensitivity.py`
- `backend/copilot/memory.py`
- `backend/copilot/session_context.py`
- `backend/copilot/router.py`
- `frontend/copilot.js`
- `frontend/copilot.css`
- `tests/test_copilot_file_queries.py` (new)
- `tests/test_copilot_chat_ui_contract.py` (new)
- `docs/copilot_file_query_intent_ui_fix_analysis.md` (new)
- `docs/copilot_file_query_intent_ui_fix_report.md` (new)

## Backend file-query behavior

`FileQueryIntent` provides one reusable contract for:

- action: list, count, existence, extension summary, or prior-result explanation
- optional canonical extension such as `.txt`, `.csv`, `.pdf`, `.json`,
  `.docx`, `.xlsx`, `.yaml`, or a safe explicit dotted extension
- optional severity scope
- requested limit
- latest-scan scope and descending risk sort
- correction and follow-up state

`query_files` reads the existing tenant-scoped scan report. It normalizes and
filters extensions before sorting/limiting, so a `.txt` request cannot return a
different file type. Each returned row is derived from scan evidence and is
bounded before JSON serialization. The deterministic response includes the
filename, extension, severity, score, safe origin, finding signals,
recommendation when present, and scan ID.

The general `top N files` route uses the same evidence path without an
extension filter, preserving the existing top-risk behavior while removing its
provider dependency.

## PDF files versus PDF reports

File-list language such as `top 5 pdf files` and `.pdf extension files` now
routes to `file_query_list`. It does not create an artifact.

Artifact routing remains active only for explicit report operations such as
`give me a PDF report`, `export report as PDF`, `generate summary PDF`, or
`open PDF Composer`. The existing report composer and signed-download behavior
were not weakened or replaced.

## No-result and evidence safety behavior

A zero-match extension filter is a successful evidence result rather than a
tool failure. The response states, for example:

`I found 0 .txt files in the latest scan.`

It also identifies the scan used. It does not substitute other extensions,
invent examples, or call a model to fill missing filenames. Provider failures
therefore do not change list, count, existence, or extension-summary answers.

The file evidence classifier now uses whole-word file terms, avoiding false
positives such as `profile`. Production rendering contains no placeholder-path
fallback. Viewer path safety remains filename-only; full local paths are not
exposed.

## Correction and follow-up behavior

The service persists a sanitized `last_file_query` frame containing the action,
extension, limit, severity, scan, and result count. It uses that frame for:

- `what about csv?`
- `only .pdf extension files`
- `there are different extensions, I wanted txt`
- `those files do not exist` / `you made them up`
- `why?` / `explain` after a file result

Corrections re-run the evidence query and briefly identify that the result was
re-checked. A previous zero remains an evidence-backed zero. A prior result is
never replaced with model-generated filenames.

Cancellation detection now removes the cancel phrase and examines residual
text. `nevermind` alone cancels, while `nevermind just give top 5 csv files`
executes the new CSV query.

## Notification dismissal

Each insight renders as two sibling controls:

- the body action retains the existing `/insights/{id}/action` behavior
- the visible close control calls `/insights/{id}/dismiss`

The close handler calls `preventDefault()` and `stopPropagation()`, removes the
card, updates the badge, and records the ID in `sessionStorage`. A dismissed
item therefore does not immediately reappear during the current UI session,
even if the dismiss request later fails. Clicking the body still opens/sends
the insight action.

## Edit-message replacement

The edit control now opens a textarea inside the selected user message bubble
with explicit save and cancel controls. Saving:

1. removes all assistant and user bubbles after the edited message;
2. replaces the original bubble text in place;
3. sends `PUT /conversations/{conversation_id}/messages/{turn_index}`;
4. truncates persisted conversation memory at that user turn;
5. clears stale derived session context; and
6. regenerates and appends only the replacement assistant response.

The endpoint keeps the existing viewer authentication and tenant scope and
rejects conversation-ID mismatches. Copy behavior and its fallback remain
unchanged.

## Tests added and updated

Backend coverage verifies:

- `.txt` filtering, descending risk order, safe origin, signals, remediation,
  and scan ID
- honest zero results without invented paths
- `.pdf` file listing versus explicit PDF report generation
- PDF-report correction to `.pdf` file listing
- cancel plus new CSV request
- provider-down deterministic count/list behavior
- nonexistent-file correction and evidence re-check
- `why?` after a zero result
- general top-risk file behavior
- bounded payloads for large finding rows
- whole-word evidence classification

Conversation/UI coverage verifies history truncation, invalid edit indexes,
separate notification action/dismiss controls, propagation blocking,
session-stable dismissal, inline editing, the replacement endpoint, downstream
removal, no append-via-composer behavior, and preserved copy behavior.

## Commands run and full results

- `python -m compileall backend`
  - exit code 0
- `python -m unittest discover tests`
  - exit code 0
  - `Ran 224 tests in 20.905s`
  - `OK (skipped=1)`
- `node --check frontend/copilot.js`
  - exit code 0

The primary Copilot frontend is plain JavaScript and has no dedicated package
test/build runner. Its interaction contracts are covered by the focused Python
tests, and the final script received a Node syntax check.

## Runtime verification

A direct replay against the current latest scan with all provider calls forced
down produced evidence-backed results:

- TXT: 0 matching files with the real latest scan ID
- PDF: 12 matching files; top 5 listed; no artifact created
- corrected `.pdf` request: same evidence file route; no artifact created
- CSV after `nevermind`: 34 matching files; top 5 listed
- extension summary: `.bak 8`, `.csv 34`, `.docx 47`, `.env 8`, `.json 46`,
  `.kdbx 1`, `.pdf 12`, `.pem 5`, `.sql 3`, `.xlsx 23`, `.yaml 5`

No replay answer contained `/path/to/`, an unfiltered extension, or
`scan=unknown`.

## Manual verification steps

1. Open Copilot and submit `give me top 5 txt files`; confirm only `.txt` rows
   appear, or the response states a scan-backed zero.
2. Submit `give me top 5 pdf files`; confirm file rows appear and no report
   artifact is generated.
3. Submit `give me a PDF report`; confirm the existing Composer artifact flow
   still runs.
4. Submit `nevermind just give top 5 csv files`; confirm CSV rows are returned.
5. Disable the local provider and repeat an extension query; confirm the same
   deterministic evidence response is returned.
6. Click an insight body; confirm its action reaches Copilot. On another insight,
   click the close icon; confirm it disappears without sending a message and
   stays hidden for the tab session.
7. Send two user turns, edit the first inline, and save. Confirm the first text
   is replaced, all later bubbles are removed, and one regenerated assistant
   response follows it. Confirm copy still copies the selected message.

## Remaining risks

- Natural-language extension recognition is intentionally conservative. Safe
  explicit dotted extensions are supported, but an uncommon bare extension may
  require `.ext` or the word `extension` to avoid misclassifying ordinary text.
- Filename-only display can be ambiguous when two authorized assets share the
  same basename. This retains the product's current path-disclosure policy;
  origin and scan ID provide additional context.
- Conversation truncation uses an atomic file replacement, but truncation and
  regenerated append are two operations rather than one cross-request lock.
  Two simultaneous edits to the same conversation could race. The normal UI
  prevents concurrent sends, so this is a residual multi-client/API risk.
- Frontend interaction verification is contract-level plus JavaScript syntax
  checking because this frontend has no browser unit-test runner. The manual
  steps above remain necessary for final visual/event verification.
