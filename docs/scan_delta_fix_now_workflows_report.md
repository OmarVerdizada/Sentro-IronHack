# Scan Delta and Fix-Now Workflows Report

Date: 2026-07-03
Branch: `copilotv2`

## What Was Added

Added two deterministic, evidence-grounded DSPM Copilot workflows:

- `scan_delta`: compares the latest scan with the previous scan.
- `fix_now_top_risks`: ranks the top five risks from the whole latest scan.

Both workflows are local-only, zero-provider, and use the canonical answer/evidence contract.

## Scan Delta Behavior

The scan delta route handles prompts such as:

- `nə dəyişib?`
- `son scan əvvəlkindən pisdir?`
- `what changed since last scan?`
- `compare latest scan with previous scan`

Behavior:

- Loads the latest scan and previous scan from existing local scan history.
- If no previous scan exists, returns a clear no-previous-scan answer.
- Uses file-level finding counts only.
- Reports total finding count delta, severity deltas, new/resolved/common counts, average risk score delta when available, posture delta when available, verdict, top changes, and next best action.
- Stores `answer_type=scan_delta`.
- Sets conversation topic to `scan_comparison`.

## Fix-Now Top 5 Ranking Policy

The fix-now route handles prompts such as:

- `ilk nəyi düzəldim?`
- `what should I fix first?`
- `top 5 fix-now risk göstər`
- `ən vacib 5 riski prioritetləşdir`

Ranking is deterministic across the whole latest scan unless the user explicitly says `onlardan` / `from those`.

Policy:

1. Severity priority: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`.
2. Risk score descending.
3. Credential/secret types before other categories when severity and score are tied.
4. Stable tie-breaker by finding name/id.

Each item includes a type-aware first action from the existing remediation policy.

## Evidence and Metric Contract

Both workflows use `CanonicalAnswer`.

Scan delta:

- `answer_type=scan_delta`
- `metric=file_level_finding_count`
- evidence includes latest scan and previous scan when available
- counts include severity deltas, new, resolved, common, and total delta

Fix-now:

- `answer_type=fix_now_top_risks`
- `metric=file_level_finding_count`
- items are canonical findings for the top five
- metadata includes `ranking_policy=severity,risk_score,credential_first,name`

Answers include compact evidence lines such as:

- `Skanlar: previous=<id>, latest=<id>  Metrik: file_level_finding_count`
- `Scan: <id>  Metric: file_level_finding_count`

Raw detector-hit counts are not presented as finding counts.

## ConversationState Updates

After scan delta:

- `last_answer.answer_type=scan_delta`
- `current_topic=scan_comparison`

After fix-now:

- `last_answer.answer_type=fix_now_top_risks`
- `current_topic=risk_triage`
- `focus_entity=shown_list`
- `last_shown_items` contains the top five safe finding summaries

Follow-ups such as `onlardan ən risklisi hansıdır?` use the shown fix-now list and remain zero-provider.

## Files Changed

- `backend/copilot/structured_queries.py`
- `backend/copilot/professional_workflows.py`
- `backend/copilot/service.py`
- `tests/test_scan_delta_fix_now_workflows.py`
- `tests/test_professional_copilot_followups.py`
- `docs/scan_delta_fix_now_workflows_report.md`

## Tests Added or Updated

Added `tests/test_scan_delta_fix_now_workflows.py` covering:

- no previous scan
- scan delta with previous scan
- English scan comparison
- Azerbaijani fix-now top five
- English fix-now top five
- `onlardan` still using shown list
- follow-up after fix-now using fix-now shown list
- previous-answer condense after scan delta
- no metric ambiguity

Updated professional follow-up tests so bare `what should I fix first?` and `prioritetləşdir` now expect the new whole-scan fix-now workflow.

## Commands Run

```powershell
git status
git branch --show-current
git log --oneline -8
python -m unittest tests.test_scan_delta_fix_now_workflows -v
python -m compileall backend/copilot
python -m unittest tests.test_conversation_state_v2_topic_switching -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest discover tests
```

## Test Results

Initial TDD red run:

```text
python -m unittest tests.test_scan_delta_fix_now_workflows -v
FAILED (failures=7)
```

Final targeted results:

```text
python -m unittest tests.test_scan_delta_fix_now_workflows -v
Ran 9 tests in 1.837s
OK

python -m compileall backend/copilot
exit code 0

python -m unittest tests.test_conversation_state_v2_topic_switching -v
Ran 9 tests in 2.312s
OK

python -m unittest tests.test_zero_provider_performance_pass -v
Ran 5 tests in 2.251s
OK

python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
Ran 7 tests in 1.713s
OK

python -m unittest tests.test_professional_copilot_followups -v
Ran 12 tests in 2.198s
OK
```

Full discovery:

```text
python -m unittest discover tests
Ran 662 tests in 66.620s
OK
```

## Remaining Limitations

- Scan delta compares file-level finding identities based on existing safe identifiers or filename plus finding types; it does not inspect raw sensitive values.
- Posture delta is included only when posture score metadata is present in reports.
- Average risk score delta is a summary signal, not a replacement for severity-based prioritization.
- Russian output was not expanded for these new workflows beyond existing fallback behavior.

## Safety Notes

- No dependencies added.
- No cloud or external APIs added.
- No runtime shell/Git/file/browser/MCP/code-execution tools exposed.
- No raw secrets or sensitive values stored.
- No push performed.
- `main` was not touched.
