# Professional Copilot Upgrade — Audit & Fix Report

Date: 2026-07-03
Branch: `copilotv2` (main untouched, no push)

## What was analyzed

Audited the latest professional-workflow upgrade for context correctness,
evidence grounding, speed, Azerbaijani quality, and regressions. Files reviewed:

- `backend/copilot/professional_workflows.py`
- `backend/copilot/service.py` (professional-followup handlers + dispatch)
- `backend/copilot/session_context.py`
- `backend/copilot/structured_queries.py`
- `backend/copilot/skill_renderers.py`
- `backend/copilot/remediation_policy.py`
- `backend/copilot/language_validator.py` (terminal validator wraps all responses)
- `backend/copilot/guardrails.py`
- `tests/test_professional_copilot_followups.py`

## Real issues found

1. **Evidence gap (grounding):** The risk-type breakdown said "counted at file
   level from the latest scan" but never named the **scan_id**. Task rule #2
   requires DSPM facts grounded in `scan_id` / count source. Real weakness.
2. **Silent scope inheritance (correctness):** For "which findings are
   credentials?" (no severity, no back-reference), the handler silently
   inherited `last_requested_severity` from session, scoping the count to (e.g.)
   critical without the user asking. This can under-count and mislead.
3. **Redundant I/O (speed):** `_handle_risk_type_breakdown` read the scan report
   twice (once for findings, once for scan_id).
4. **Missing-context UX:** "onlardan ən risklisi hansıdır?" with no prior list
   fell through to the general provider path instead of giving a smart
   clarification — i.e. an explicit follow-up got a non-deterministic answer.
5. **Overlap ambiguity:** In a full risk-type breakdown a finding with multiple
   types is counted in each category, so category counts could sum above the
   total with no note explaining it.

No regressions were found in Prompt 2–7 behavior (all pre-existing tests pass),
and the new routes were already zero-provider — so nothing there needed a fix.

## Fixes made

- **`professional_workflows.py`**
  - `render_risk_type_breakdown` now takes `scan_id` and renders a grounded
    evidence line via new `_breakdown_evidence` (AZ/EN/RU): e.g.
    "Sübut: `<scan_id>` skanı üzrə fayl səviyyəsində sayılıb."
  - Full breakdown adds a short "a finding can match more than one type" note
    only when categories actually overlap.
  - New `refers_to_previous_set(message)` helper ("onlardan / from those / …").
  - Riskiest now triggers when a list exists **or** the user explicitly points
    back at the previous set, so a missing-context follow-up yields a
    clarification instead of a provider call.
- **`service.py`**
  - `_report_findings_with_id` reads the report **once** and returns
    `(findings, scan_id)`; breakdown uses that scan_id in text, sources, and audit.
  - Severity is now inherited from session **only** when the message explicitly
    references the previous set; otherwise the breakdown counts globally.
  - Riskiest/triage with an empty list now return a deterministic clarification
    (`task_type = "clarification_followup"`) instead of deferring.

## Speed

- Removed the duplicate scan-report read in the breakdown path (one read now).
- All professional workflows remain zero-provider: `provider_call_count == 0`,
  `provider_final_called == false`, `translator_called == false`. Verified by the
  terminal-validator wrapper and audit fields; the missing-context clarification
  is deterministic too (previously it reached the provider).

## Azerbaijani quality

- Verified active-route strings contain none of the banned forms
  (`gore/eded/tapinti/istifade/secilmis/melumat/reviewyın/restrict giriş/…`).
  Natural forms used: `ləğv edin`, `rotasiya edin`, `maskalayın`, `yenidən skan
  edin`, `tapıntı`, `məlumat`, `seçilmiş`. Technical tokens preserved.

## Tests added / updated

`tests/test_professional_copilot_followups.py` (now 12 tests):

- breakdown test now asserts the **scan_id** appears in evidence, scope label
  `kritik`, and `tools_used == ["structured_count_findings"]`.
- **New** `test_breakdown_global_scope_does_not_inherit_session_severity` — prior
  list was CRITICAL but "which findings are credentials?" counts globally (2, not 1).
- **New** `test_riskiest_missing_context_asks_clarification` — "onlardan ən
  risklisi" with no list → `clarification_followup`, no tools, not invented.
- **New** `test_compare_latest_scan_with_previous` — compare route is not hijacked.
- Updated `test_no_context_defers_gracefully` to check deferral for a fresh
  superlative with no back-reference.
- Scan fixture gained a HIGH credential file so global vs critical scope differ.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest discover tests
```

## Test result

- Targeted: `Ran 12 tests ... OK`.
- Full suite: see final run — all pass (614 tests).

## Remaining limitations

- Riskiest/triage reason over the **shown list** (session memory), clearly stated
  in the answer; a "riskiest across the whole scan" mode was intentionally not
  added to keep answers evidence-bounded and fast.
- Risk-type breakdown counts at file level from the latest scan only (no
  cross-scan history).
- Russian parity for the new renderers exists but is less exercised than AZ/EN.
- No new dependencies, cloud/external APIs, or runtime shell/file/browser/MCP
  tools were introduced; local-only architecture preserved.
