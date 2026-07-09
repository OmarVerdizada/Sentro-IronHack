# Prompt 5 Random / Next-Unshown Selection + Session Memory Report

## What Was Broken
- `selection_mode` was preserved by Prompt 4 plans but ignored by execution.
- `get_findings_by_severity()` always returned top-N findings and could not exclude previously shown items.
- Follow-up requests such as `başqa biri üçün yəni` could fall through as general/provider questions.
- Session context stored only basic shown-item state and did not track severity, selection mode, task type, or avoided IDs.
- Random/single requests could be understood as `limit=1` but still execute like a normal top list.

## Root Causes
- `backend/copilot/tools.py::get_findings_by_severity()` accepted only `severity` and `limit`.
- `backend/copilot/service.py` called the tool without `selection_mode` or `exclude_ids`.
- `backend/copilot/planner.py::_selection_mode()` missed proper Azerbaijani follow-up text after normalization.
- `backend/copilot/session_context.py::build_context()` did not persist compact selection memory or cap shown/avoided lists.

## Files Changed
- `backend/copilot/tools.py`
- `backend/copilot/session_context.py`
- `backend/copilot/planner.py`
- `backend/copilot/service.py`
- `tests/test_random_next_unshown_selection.py`
- `tests/test_session_selection_memory.py`
- `tests/test_followup_another_one.py`
- `docs/prompt5_random_next_session_memory_report.md`
- `00_Index/Open-Gaps.md`
- `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md`

## Selection Mode Behavior
- `top`: preserves existing priority-sorted behavior.
- `random`: samples from matching findings, honors `exclude_ids`, and supports deterministic test seeding.
- `next_unshown`: returns the first priority-sorted finding not present in `exclude_ids`.
- `representative` and `explicit`: currently behave like top-priority selection.

## Random Behavior
- Random requests pass `selection_mode="random"` to execution.
- Runtime random sampling uses the remaining candidate pool after exclusions.
- Tests use `seed` for deterministic results.
- The tool never returns more than the requested safe limit.

## Next-Unshown Behavior
- Another-one follow-ups use `selection_mode="next_unshown"` and session-derived `exclude_ids`.
- If all candidates are excluded, the tool returns an empty no-more-results payload instead of silently repeating.
- The renderer returns a clear no-new-unshown message.

## Follow-Up Another One
- Recognized variants include Azerbaijani/ASCII/English forms such as `başqa biri`, `basqa biri`, `another one`, `different one`, `next one`, and `növbəti`.
- With prior selection context, severity and limit are inherited and a different finding is selected.
- Without prior context, the response asks which severity the user wants and performs no retrieval.

## Session Memory
- Added compact fields: `last_requested_severity`, `last_requested_limit`, `last_selection_mode`, `last_task_type`, `last_shown_items`, `avoided_item_ids`, `last_unshown_pool_ids`, and `last_answer_structured_payload`.
- `last_shown_items` is capped at 20.
- `avoided_item_ids` is capped at 50.
- `last_unshown_pool_ids` is capped at 100.
- Stored items use sanitized IDs/names, severity, risk score, and risk types; raw secret values are not stored.

## Tests Added Or Updated
- Added `tests/test_random_next_unshown_selection.py`.
- Added `tests/test_session_selection_memory.py`.
- Added `tests/test_followup_another_one.py`.
- Existing Prompt 2/3/4 and conversation regression tests were run to preserve fast paths and planner behavior.

## Commands Run
- `python -m unittest tests.test_random_next_unshown_selection -v`
- `python -m unittest tests.test_session_selection_memory -v`
- `python -m unittest tests.test_followup_another_one -v`
- `python -m unittest tests.test_greeting_status_simple_fast_paths -v`
- `python -m unittest tests.test_limit_parser_intent_router -v`
- `python -m unittest tests.test_ai_planner_structured_decision -v`
- `python -m unittest tests.test_ai_planner_validation -v`
- `python -m unittest tests.test_ai_planner_routing_preserves_fast_paths -v`
- `python -m unittest tests.test_conversation_critical_failures -v`
- `python -m unittest tests.test_conversation_failure_repro -v`
- `python -m unittest tests.test_language_final_fixes -v`
- `python -m compileall backend/copilot`
- `python -m unittest discover tests`

## Test Results
- Prompt 5 targeted tests passed.
- Prompt 2/3/4 targeted tests passed.
- Full unittest discovery passed: 560 tests.
- Compile check passed.
- Requested module `tests.test_az_output_quality_and_corrections` does not exist; closest existing suite `tests.test_language_final_fixes` passed.
- Requested module `tests.test_intent_router_retrieval_gate` does not exist; related retrieval-gate suites passed.

## Deferred
- Prompt 6: type-aware step-by-step remediation renderer.
- Prompt 7: terminal language validator and previous-answer re-render.
