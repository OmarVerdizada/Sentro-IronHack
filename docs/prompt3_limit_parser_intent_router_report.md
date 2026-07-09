# Prompt 3 Limit Parser + Intent Router Report

## What Was Broken
- Limit parsing selected the first numeric phrase, so `10 eded ... verme ... 1 eded ... ver` could keep `10`.
- `eded` / `ədəd` was treated like a count signal instead of an item/unit word.
- `1 ədəd random` and `random 1 ədəd` could be routed as count/general instead of a finding selection request.
- Single finding + remediation/teaching messages did not consistently preserve `limit=1`.
- Router and planner did not carry enough metadata for later random/next-unshown phases.

## Root Causes
- `backend/copilot/planner.py::requested_limit()` used first-match numeric patterns and had no negation model.
- Planner count detection included `eded` as a count term and did not require count-question intent.
- `backend/copilot/intent_router.py::_limit()` matched unrelated numbers too broadly.
- Follow-up list-plus-remediation paths could lose the previous list limit if no new number was present.

## Files Changed
- `backend/copilot/planner.py`
- `backend/copilot/intent_router.py`
- `tests/test_limit_parser_intent_router.py`
- `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md`
- `docs/prompt3_limit_parser_intent_router_report.md`

## New Limit Parser Behavior
- Added `parse_limit_with_negation()` and `LimitParseResult`.
- Ignores numbers near negation such as `verme/vermə`, `yox`, `deyil`, `not`, and `dont`.
- Prefers positive numbers near request verbs such as `ver`, `give`, `show`, `list`, `goster`, and `cixart`.
- Supports single-item forms such as `1 ədəd`, `random 1 ədəd`, `bir dənə`, `one`, and `single`.
- Keeps existing caps: planner limit is capped at 25; router entity limit is capped at 50.

## Count Vs Item Selection
- Count requires count-question signals such as `how many`, `nece eded`, `sayi/sayin`, `count`, or `eded ... var`.
- `eded/ədəd` alone no longer means count.
- Item-selection verbs and random/single signals route to list/selection behavior, not count.
- Existing count routes such as `neçə ədəd medium tapıntı var?` and `how many critical alerts?` still route as severity counts.

## Random / Single Parsing
- Random requests carry `selection_mode="random"` in planner/route metadata.
- Random/single requests default to `limit=1` when no explicit positive limit is present.
- Context severity is used for `1 ədəd random` / `random 1 ədəd` when the current message lacks severity.
- Actual random sampling and next-unshown execution remain deferred to Prompt 5.

## Deferred
- Prompt 4: broad structured AI planner redesign.
- Prompt 5: actual random sampling, next-unshown selection, exclude IDs, and session selection memory.
- Prompt 6: type-aware step-by-step remediation renderer.
- Prompt 7: full terminal language validator and previous-answer re-render.

## Tests Added Or Updated
- Added `tests/test_limit_parser_intent_router.py` with 12 parser/router regression tests.
- Covered negation, ASCII/Unicode Azerbaijani, English correction, random/single selection, single remediation/teaching, count preservation, general numeric non-misclassification, list preservation, and limit caps.

## Commands Run
- `python -m unittest tests.test_limit_parser_intent_router -v`
- `python -m unittest tests.test_greeting_status_simple_fast_paths -v`
- `python -m unittest tests.test_general_question_no_dashboard_prefix -v`
- `python -m unittest tests.test_simple_arithmetic_fast_path -v`
- `python -m unittest tests.test_retrieval_gate_no_random_dashboard -v`
- `python -m unittest tests.test_dashboard_data_tooling -v`
- `python -m unittest tests.test_required_copilot_capabilities -v`
- `python -m unittest tests.test_conversation_critical_failures -v`
- `python -m unittest tests.test_conversation_failure_repro -v`
- `python -m unittest tests.test_copilot_contract_layer -v`
- `python -m unittest tests.test_copilot_contract_integration -v`
- `python -m unittest tests.test_copilot_mvp.CopilotMvpTests.test_limit_correction_reuses_previous_critical_context -v`
- `python -m unittest tests.test_session_complaint_resolver -v`
- `python -m compileall backend/copilot`
- `python -m unittest discover tests`
- `rg` static searches for limit parsing, negation/random examples, and selection/remediation metadata.

## Test Results
- Targeted Prompt 3 tests: 12 passed.
- Full backend unittest discovery: 532 passed.
- Compile check: passed.
