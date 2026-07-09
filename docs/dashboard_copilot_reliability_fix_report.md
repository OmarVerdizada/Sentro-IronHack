# Dashboard Copilot Reliability Fix Report

## Scope

This pass focused on backend Copilot reliability for dashboard-visible findings data, especially MEDIUM count/list/compare requests, Azerbaijani/transliterated wording, and complaint/meta messages after a previous DSPM result.

No external providers, remote models, new agents, heavy dependencies, or GitHub operations were added. Ollama remains the local default for model-backed paths.

## Reproduced Failures

- `nələrədəbilirsən` / glued Azerbaijani capability text could escape deterministic handling.
- `neçə ədəd medium tapıntı var?` did not reliably return the dashboard MEDIUM count.
- `2 dənə medium tapıntı çıxart və müqayisə et` could fall through to provider/planner paths instead of using scan data deterministically.
- Short complaint/meta messages such as `are u okay?`, `you are not okay`, `now?`, `niyə?`, `bəs indi necə?`, `bu nedi çıxartdın indi`, and `nə əlaqə` could reuse selected finding context.
- `nələr etməliyəm` inside a DSPM request could tie with capability-help detection and route incorrectly.
- Critical routes briefly regressed when generic severity routing caught CRITICAL requests before the existing critical handlers.

## Root Causes

- Severity routing was too CRITICAL-centered and did not have deterministic MEDIUM/HIGH/LOW count/list/compare task types.
- Complaint routing used previous selected-item context for repair-style responses instead of treating complaint/meta messages as non-DSPM visible replies.
- Language understanding over-expanded `neler` into a glued capability token in remediation phrases like `neler etmeliyem`.
- Plain `nece/how` was too easily interpreted as a count signal when only session context supplied the severity.
- Generic severity routes were initially too broad and intercepted established CRITICAL list/detail workflows.

## Dashboard Data Source

The Copilot uses the same persisted scan report data as the dashboard:

- Dashboard scan reports are saved/read through `backend/store.py` scan history/report helpers.
- Copilot severity tools read latest scan report data through `backend/copilot/tools.py`.
- Regression fixtures verify MEDIUM count/list behavior against the same latest scan report shape used by dashboard summaries.

## Fixes

- Added deterministic planner task types for non-critical severity requests:
  - `severity_count`
  - `severity_findings_list`
  - `severity_findings_compare`
- Scoped those generic severity routes to non-CRITICAL severities so existing CRITICAL list/detail/remediation behavior remains unchanged.
- Added deterministic service rendering for severity count/list/compare using `get_findings_by_severity` only.
- Added session-context severity inference for short count corrections such as `niye verebilmiyesen ki 13 eded var da`.
- Added short complaint/meta routing for `now?`, `niye?`, `bes indi nece?`, and their Unicode/mangled variants.
- Changed complaint handling to avoid DSPM tools, selected-item detail lookup, planner/provider calls, and translation calls.
- Preserved a safe previous-list count summary in complaint repair when current-session context has one.
- Added controlled vocabulary for MEDIUM/HIGH/LOW, count/list/compare words, and glued Azerbaijani capability forms.
- Added tie-break priority so list-plus-remediation beats plain findings-list when both score equally.

## Tests Added

- `tests/test_dashboard_copilot_reliability_regression.py`
  - MEDIUM count/list/compare
  - noisy Azerbaijani/transliterated compare
  - selected-item complaint isolation
  - zero provider/translator assertions
- `tests/test_dashboard_data_tooling.py`
  - latest scan MEDIUM count matches tool payloads
  - severity distribution matches dashboard-style summary
- `tests/test_session_complaint_resolver.py`
  - complaint/meta planner routes do not request evidence
  - count corrections inherit session severity safely

## Verification Notes

Targeted suites pass for language understanding, critical conversation regressions, dashboard reliability, dashboard data tooling, session complaint resolver, Copilot MVP, service, and deep regression coverage.

`tests.test_azerbaijani_ux_repair` and `tests.test_canned_response_cache` are not present in this checkout, so direct module runs fail with `ModuleNotFoundError`.

## Remaining Notes

- Some deterministic Azerbaijani severity-rendered text is ASCII transliteration to avoid known mojibake/translation issues in local fallback paths.
- Broader natural-language polish can be improved later, but this fix intentionally keeps routing and evidence behavior small and deterministic.
