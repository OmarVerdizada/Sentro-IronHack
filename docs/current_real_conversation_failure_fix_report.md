# Current Real Conversation Failure Fix Report

## Files changed

- `backend/copilot/severity.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/planner.py`
- `backend/copilot/service.py`
- `backend/copilot/workflow.py`
- `backend/copilot/guardrails.py`
- `backend/copilot/language_validator.py`
- `tests/test_current_real_conversation_failure_fix.py`
- `tests/test_ai_planner_routing_preserves_fast_paths.py`
- `tests/test_ai_planner_structured_decision.py`
- `tests/test_ai_planner_validation.py`
- `tests/test_dashboard_copilot_reliability_regression.py`
- `tests/test_session_complaint_resolver.py`

## Root causes fixed

- Azerbaijani severity suffixes were matched only as bare words. Added a shared suffix-tolerant severity parser used by the router, planner, and service count paths.
- Count questions could fall through to planner/free-form routes or reuse selected-item context. Count routes now use deterministic structured count sources and meta/count-conflict replies avoid selected findings.
- Complaint and meta follow-ups were overmatched as selected-finding questions. Added deterministic `count_conflict_explanation`, `why_previous_answer`, and `complaint_about_wrong_route` handling.
- Selected finding context was too broad for "why" and complaint messages. It now requires explicit selected-item references for selected-finding risk/detail paths.
- Azerbaijani rendering was being corrupted by English cleanup/translation paths and a bad `yoxla -> review` cleanup rule. Native Azerbaijani deterministic renderers are used for the fixed paths, and known mixed-language corruptions are validator failures.
- Single random finding step-by-step requests were hijacked by the compound workflow/planner path. They now use the deterministic single-finding remediation renderer without provider calls.
- Comparative severity count wording such as "high vs critical" could collapse to one severity count. It now routes to severity distribution.
- Severity distribution risk-type lines used `api_key: 1`/`private_key: 1`, which looked like unmasked secrets to the validator. They now use count wording.

## Tests run

- `python -m compileall backend/copilot`
  - Result: passed.
- `python -m unittest discover tests`
  - Result: passed, `Ran 600 tests in 117.549s`, `OK`.
- Targeted regression checks were also run during development for the new transcript, Prompt 6/7 language paths, contract routes, planner fast paths, complaints, and related compatibility tests.

## Remaining limitations

- The default response language remains the existing service policy when no UI/session language is selected; this fix does not redesign language preference selection.
- Some older Azerbaijani strings outside the exercised deterministic paths still contain legacy mojibake and were not rewritten to avoid broad unrelated churn.
- Runtime Copilot users still receive only DSPM-safe deterministic/tool routes; no shell, Git, file, browser, MCP, or code-execution tools were exposed.
