# Prompt 4 AI Planner Structured Decision Report

## What Was Broken
- Compound, random, follow-up, correction, and teaching requests could be answered by deterministic contract routes before planner involvement.
- `plan_request()` returned heuristic plans for trusted tasks, including list/remediation tasks that now need AI planning.
- `_coerce_plan()` could overwrite model-provided limit, severity, selection mode, and remediation metadata.
- Planner output had no strict schema or allowlisted tool validation.
- Planner audit metadata was incomplete in deterministic execution branches.

## Root Causes
- `backend/copilot/planner.py::_HEURISTIC_TRUSTED_TASKS` skipped provider planning for too many compound tasks.
- `backend/copilot/service.py` handled contract routes before checking whether a message required AI planning.
- The old provider planner accepted legacy route-plan JSON, not a constrained planner-decision schema.
- Service audit branches hard-coded `provider_planning_called=False` for deterministic renderers.

## Files Changed
- `backend/copilot/planner.py`
- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `tests/test_ai_planner_structured_decision.py`
- `tests/test_ai_planner_validation.py`
- `tests/test_ai_planner_routing_preserves_fast_paths.py`
- Existing regression tests updated where Prompt 4 intentionally changes planner-call expectations.
- `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md`

## AI Planner Schema
- Added `StructuredPlannerDecision` with JSON-only fields:
  `intent`, `confidence`, `language`, `response_language`, `severity`, `limit`,
  `selection_mode`, `exclude_ids`, `needs_dspm_evidence`, `needs_step_by_step`,
  `needs_previous_answer`, `allowed_tools`, `renderer`, `provider_final_allowed`,
  and `clarifying_question`.
- Added `PlannerValidationResult` for safe accept/reject handling.
- The planner prompt now asks for a structured decision only and forbids final prose,
  invented findings, unsupported tools, and chain-of-thought.

## When Planner Runs
- Planner runs for ambiguous, compound, follow-up, correction, random, translation-related,
  and teaching/remediation requests.
- Examples covered by tests include random finding remediation, negated limit correction,
  `1 eded random`, noisy Azerbaijani compound remediation, pronoun follow-up remediation,
  and teaching requests.

## When Planner Does Not Run
- Greeting, status, capability, simple arithmetic, clear severity counts, posture/summary-style
  deterministic routes, and clear list routes remain fast-path deterministic.
- Prompt 2 and Prompt 3 regression tests still cover these paths.

## Planner Validation Rules
- JSON must parse to an object and satisfy the schema.
- `intent`, `severity`, and `selection_mode` must be known.
- `confidence` is clamped to `0..1`; low confidence routes to clarification when valid.
- `limit` is capped at 25 in planner decisions.
- `provider_final_allowed` is forced false for DSPM-evidence questions.
- Schema-only failures fall back to heuristic behavior for backward-compatible no-op mocks.

## Allowlisted Tool Protection
- Planner `allowed_tools` must be in the backend DSPM tool allowlist.
- Shell, Git, file, browser, MCP, and code-execution tool names are rejected.
- Rejected unsafe planner output routes to a safe clarification/fallback and does not execute actions.

## Heuristic Overwrite Prevention
- AI-planned cases are mapped with `_route_plan_from_decision()` instead of `_coerce_plan()`.
- Validated planner fields are preserved: `limit`, `severity`, `selection_mode`,
  `needs_step_by_step`, `renderer`, `needs_previous_answer`, and `provider_final_allowed`.
- Deterministic caps and backend execution gates still apply.

## Tests Added Or Updated
- Added `tests/test_ai_planner_structured_decision.py`.
- Added `tests/test_ai_planner_validation.py`.
- Added `tests/test_ai_planner_routing_preserves_fast_paths.py`.
- Updated older deterministic-only regressions to mock structured planner decisions for Prompt 4 planner cases while still forbidding provider final answers.

## Commands Run
- `python -m unittest tests.test_ai_planner_structured_decision -v`
- `python -m unittest tests.test_ai_planner_validation -v`
- `python -m unittest tests.test_ai_planner_routing_preserves_fast_paths -v`
- `python -m unittest tests.test_greeting_status_simple_fast_paths -v`
- `python -m unittest tests.test_limit_parser_intent_router -v`
- `python -m unittest tests.test_conversation_critical_failures -v`
- `python -m unittest tests.test_conversation_failure_repro -v`
- `python -m unittest tests.test_language_final_fixes -v`
- `python -m unittest tests.test_analyze_find_fix_regression -v`
- `python -m compileall backend/copilot`
- `python -m unittest discover tests`

## Test Results
- Prompt 4 targeted tests passed.
- Prompt 2 and Prompt 3 targeted tests passed.
- Full unittest discovery passed: 547 tests.
- Compile check passed.

## Deferred
- Prompt 5: actual random sampling, next-unshown selection, exclude IDs, and richer selection memory.
- Prompt 6: type-aware step-by-step remediation renderer.
- Prompt 7: previous-answer re-render and full terminal language validator.
