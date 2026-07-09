# Golden Transcript Eval and Planner Accuracy Report

Date: 2026-07-03
Branch: `copilotv2`

## Summary

Added a lightweight golden transcript evaluation harness and planner accuracy suite for realistic multi-turn DSPM Copilot behavior. The harness exercises the real `handle_chat` path with one shared `conversation_id` per transcript, local scan fixtures, session state, audit metadata, canonical payloads, and hard provider-call budget checks.

## Harness Design

New helper:

- `tests/golden/harness.py`

Core types:

- `GoldenTurn`
- `GoldenTurnResult`
- `GoldenTranscriptResult`
- `run_golden_transcript(...)`

The runner:

- creates a local tenant with previous and latest scan history;
- reuses one conversation id for all turns in a transcript;
- calls real `backend.copilot.service.handle_chat`;
- captures `ChatResponse.answer`, `ChatResponse.metadata`, latest audit detail, session context, and `last_answer_structured_payload`;
- patches planner/final/language provider calls as hard failures for deterministic transcript turns;
- validates expected/forbidden answer fragments, task type, language, provider budget, canonical answer fields, metric names, and conversation-state audit flags;
- reports failures with transcript name, turn number, and original user message.

## Transcript Groups Added

New test file:

- `tests/test_golden_real_conversations.py`

Covered transcripts:

- PDF artifact/link UX: artifact creation, link reuse, full URL, cancel, no-active-artifact clarification.
- Count correction + aggregate remediation: MEDIUM+LOW subset count, correction, aggregate scope remediation, complaint handling.
- Malformed language + language complaint: `önçük` correction, truncated `tə`, no selected-finding leakage.
- Count conflict + stale selected finding protection: canonical counts, random one-finding remediation, meta/complaint follow-ups.
- Professional workflows: shown-list riskiest, previous-answer condense, manager summary, technical remediation, next-unshown `another one`.
- Scan delta + fix-now: previous-vs-latest scan evidence, fix-now top five, shown-list follow-up, condense.

## Planner Accuracy Categories

New test file:

- `tests/test_planner_accuracy_suite.py`

Coverage:

- Deterministic routes do not call provider planner/final paths.
- Ambiguous/compound mocked structured decisions validate against the tool allowlist.
- Unsafe tools are rejected: `shell`, `git`, `file_read`, `browser`, `code_exec`, `mcp`.
- Raw count/list facts cannot preserve `provider_final_allowed=True` when DSPM evidence is needed.
- Low-confidence structured decisions clarify/fallback without provider-final permission.

## Metadata Assertions

Golden turns assert combinations of:

- `provider_call_count`
- `provider_planning_called`
- `provider_final_called`
- `translator_called`
- `answer_type`
- `metric_name`
- `canonical_answer_used`
- `selected_finding_used`
- `count_scope_used`
- `artifact_scope_used`
- response language
- canonical session payload answer type and metric

## Provider-Budget Assertions

The transcript harness blocks:

- planner provider calls;
- final provider calls;
- language-understanding provider calls.

All new golden transcript turns and deterministic planner fast-path checks assert `provider_call_count == 0`.

## Forbidden-Language Assertions

The harness blocks active-route leakage of:

- `Azərbaycanca cavab:`
- `Azerbaijani answer:`
- `Report artifact is ready`
- `Download:`
- `Source scan:`
- `I apologize`
- `You can download`
- `In the context of DSPM`
- mixed Azerbaijani/English fragments such as `unauthorized giriş`, `restrict giriş`, `reviewyın`, `reviewndı`
- `Göstərilən 10 nəticə`
- `the selected finding`

Mojibake variants of the known legacy bad strings are also blocked because some older tests and strings still render that way in this Windows console.

## Runtime Fixes Made

Small behavior fixes were required by the new evals:

- `backend/copilot/conversation_repair.py`
  - changed the Azerbaijani no-active-artifact answer from mixed `report artifact` wording to native `hesabat faylı`.
- `backend/copilot/service.py`
  - malformed-output complaints now win over language/meta complaint detectors when `önçük` is present;
  - `another one` with valid selection context uses the deterministic heuristic plan instead of calling the structured provider planner.
- `backend/copilot/planner.py`
  - low-confidence structured decisions now drop `provider_final_allowed`.

No architecture rewrite, cloud API, heavy dependency, or runtime shell/Git/file/browser/MCP/code-execution tool was added.

## Files Changed

- `backend/copilot/conversation_repair.py`
- `backend/copilot/planner.py`
- `backend/copilot/service.py`
- `tests/golden/__init__.py`
- `tests/golden/harness.py`
- `tests/test_golden_transcript_harness.py`
- `tests/test_golden_real_conversations.py`
- `tests/test_planner_accuracy_suite.py`
- `docs/golden_transcript_eval_planner_accuracy_report.md`

## Tests Added

- `tests/test_golden_transcript_harness.py`
- `tests/test_golden_real_conversations.py`
- `tests/test_planner_accuracy_suite.py`

## Commands Run

```powershell
git status
git branch --show-current
git log --oneline -8
python -m unittest tests.test_golden_transcript_harness -v
python -m unittest tests.test_golden_real_conversations -v
python -m unittest tests.test_planner_accuracy_suite -v
python -m compileall backend/copilot
python -m unittest tests.test_golden_transcript_harness -v
python -m unittest tests.test_golden_real_conversations -v
python -m unittest tests.test_planner_accuracy_suite -v
python -m unittest tests.test_language_package_consolidation tests.test_mixed_azerbaijani_repair -v
python -m unittest tests.test_scan_delta_fix_now_workflows -v
python -m unittest tests.test_conversation_state_v2_topic_switching -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest discover tests
```

## Full Test Result

Final targeted results:

- `python -m compileall backend/copilot`: exit code 0.
- `tests.test_golden_transcript_harness`: `Ran 1 test ... OK`.
- `tests.test_golden_real_conversations`: `Ran 6 tests ... OK`.
- `tests.test_planner_accuracy_suite`: `Ran 5 tests ... OK`.
- language package + mixed Azerbaijani repair: `Ran 10 tests ... OK`.
- scan delta/fix-now: `Ran 9 tests ... OK`.
- ConversationState v2: `Ran 9 tests ... OK`.
- zero-provider performance pass: `Ran 5 tests ... OK`.
- canonical answer/metric/session payload group: `Ran 7 tests ... OK`.
- professional follow-ups: `Ran 12 tests ... OK`.

Full discovery:

```text
python -m unittest discover tests
Ran 684 tests in 66.477s
OK
```

## Remaining Limitations

- The golden harness is intentionally lightweight and unittest-based; it is not a separate benchmark runner.
- Transcript assertions validate representative language quality and forbidden strings, not exhaustive Azerbaijani grammar.
- Planner accuracy uses deterministic mocked planner decisions rather than real Ollama output.
- Existing legacy/mojibake strings outside active deterministic routes were not broadly rewritten.
- The worktree had many unrelated pre-existing deletions, modifications, and untracked vault files; only task-relevant files should be staged.
