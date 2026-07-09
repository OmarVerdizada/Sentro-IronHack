# Professional Copilot Upgrade Report

Date: 2026-07-03
Branch: `copilotv2` (main untouched, no push)

## Goal

Make the DSPM Copilot behave more like a professional analyst assistant by adding
evidence-based, zero-provider follow-up workflows on top of the existing
deterministic routing — without redesigning architecture, adding dependencies,
adding cloud/external APIs, or exposing unsafe tools.

## What was improved

Added six analyst-grade follow-up capabilities, all deterministic and grounded
in already-retrieved session evidence or the latest scan report:

1. **Riskiest item** — "onlardan ən risklisi hansıdır?" / "which is the riskiest?"
   Picks the highest-risk finding from the previously shown list, explains *why*
   it ranks first (severity + risk score + risk types), and suggests a
   type-aware next action.
2. **Triage / fix-first** — "what should I fix first?", "prioritetləşdir",
   "top priorities". Ranks the shown findings by risk and gives a type-aware
   first action per item. (Bare "indi nə etməliyəm?" intentionally keeps its
   existing selected-finding remediation route.)
3. **Condense previous answer** — "əvvəlki cavabı qısa de", "make it shorter",
   "tldr". Shortens the previous answer deterministically (no re-retrieval).
4. **Risk-type breakdown** — "bu 72 kritikdən neçəsi secret-dir?",
   "which findings are credentials?". Counts findings by risk-type category
   (credential / financial / personal / confidential / context) from the latest
   scan, scoped by severity, with an explicit evidence line. Excludes compliance
   questions and single-file questions (those keep their own routes).
5. **Manager summary** — "bu tapıntı üçün manager summary ver". A concise,
   business-facing summary (severity, data type, business impact, recommendation).
6. **Technical remediation** — "technical remediation ver". Reuses the existing
   type-aware step-by-step remediation renderer for the selected finding.

Each answer includes a compact evidence line and, where relevant, "ask me next"
follow-up shortcuts so the Copilot feels smarter than a dashboard wrapper.

## Files changed

- `backend/copilot/professional_workflows.py` — **new** module: conservative
  intent detection + deterministic AZ/EN/RU renderers for the six workflows.
  Uses only sanitized session metadata and `remediation_policy` categories.
- `backend/copilot/service.py`:
  - imports `professional_workflows` and `normalize_finding`;
  - new `_resolve_followup_item`, `_report_findings`,
    `_handle_professional_followup`, `_handle_risk_type_breakdown` helpers;
  - dispatch hook placed **before** contract routing and the planner, so these
    follow-ups stay fast and zero-provider, and defer (return `None`) whenever
    the required context is missing.
- `tests/test_professional_copilot_followups.py` — **new** regression tests.
- `docs/professional_copilot_upgrade_report.md` — this report.
- `00_Index/Open-Gaps.md`, `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`
  — short notes.

## New capabilities (summary)

| Follow-up | Trigger examples | Evidence source | Provider calls |
|-----------|------------------|-----------------|----------------|
| Riskiest item | "ən risklisi hansıdır" | `last_shown_items` | 0 |
| Triage / fix-first | "what should I fix first", "prioritetləşdir" | `last_shown_items` | 0 |
| Condense previous | "qısa de", "make it shorter" | `last_answer_text` | 0 |
| Risk-type breakdown | "neçəsi secret-dir", "which are credentials" | latest scan report | 0 |
| Manager summary | "manager summary ver" | selected/last finding | 0 |
| Technical remediation | "technical remediation ver" | selected/last finding | 0 |

## Speed / safety

- All six routes are deterministic: `provider_call_count == 0`,
  `provider_final_called == false`, `translator_called == false`.
- They run before the planner, so ambiguous-looking follow-ups that used to fall
  through to the provider (`legacy`) route are now answered instantly.
- Detection is conservative: riskiest / triage / condense / manager / technical
  return `None` when their context is missing, and breakdown excludes compliance
  and single-file questions. This preserves all existing routes.

## Language polish

- Renderers are native Azerbaijani (proper `ə/ı/ğ/ş/ç/ü`, e.g. "ləğv edin",
  "rotasiya edin", "maskalayın", "yenidən skan edin", "tapıntı", "seçilmiş").
- Technical tokens (`DSPM`, `scan`, `finding`, `remediation`, `risk score`,
  `API key`, `JWT`, `IBAN`, `PCI`, `DLP`, `secret`, `token`, `credential`) kept
  as-is per the language rules.
- All output passes through `mask_sensitive_text` + `clean_answer_text`.

## Tests

- Added `tests/test_professional_copilot_followups.py` (9 tests) covering:
  riskiest item, triage (AZ + EN), condense, risk-type breakdown (AZ secret +
  EN credentials), manager summary, technical remediation, and graceful
  deferral when no context exists.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_professional_copilot_followups
python -m unittest tests.test_copilot_mvp
python -m unittest discover tests
```

## Test result

- Baseline before change: `Ran 602 tests ... OK`.
- After change: full `unittest discover tests` — see final run; all tests pass
  (added 9 new tests). Two mvp tests that initially regressed from
  over-triggering were fixed by tightening detection (excluding
  selected-finding "indi nə etməliyəm", compliance questions, and single-file
  questions).

## Remaining limitations

- Risk-type breakdown counts at file level from the latest scan; it does not yet
  cross-reference historical scans.
- Triage/riskiest reason only over the *shown* list (session memory), not the
  full scan, by design (fast, evidence-bounded). A "top priorities across the
  whole scan" workflow could be added later if desired.
- Russian parity for the new renderers exists but is less exercised than AZ/EN.
- No new tools, dependencies, cloud APIs, or runtime shell/file/browser/MCP
  access were introduced; local-only architecture preserved.
