# Canonical Answer Evidence Contract Report

Date: 2026-07-03
Branch: `copilotv2`

## What was added

Implemented an incremental canonical answer/evidence contract for factual DSPM Copilot answers.

New module:

- `backend/copilot/canonical_answer.py`

Canonical objects:

- `CanonicalAnswer`
- `MetricSpec`
- `CanonicalFinding`
- `EvidenceRef`

The canonical session payload now uses:

```text
answer_type
scan_id
metric
items
counts
evidence
metadata
language
```

## Metric definitions

Initial supported metric names:

- `file_level_finding_count` - counts files matching the finding filter.
- `raw_detection_count` - reserved for explicit detector-hit counts; not used silently for tapinti/finding counts.
- `severity_distribution_file_level` - counts files grouped by severity.
- `risk_type_file_count` - counts files mapped to risk-type categories.
- `shown_items_count` - counts displayed/selected answer items.
- `artifact_generated` - reserved for artifact/report generation metadata.

Policy implemented:

- Finding/tapinti count defaults to `file_level_finding_count`.
- Severity distributions use file-level counts.
- Risk-type breakdown uses explicit `risk_type_file_count`.
- Raw detections are not presented as finding counts.
- Converted factual routes append compact evidence lines, for example:
  `Skan: <scan_id>  Metrik: file_level_finding_count` or
  `Evidence: scan=<scan_id>, metric=file_level_finding_count, source=latest scan report`.

## Routes converted

- Severity/finding count (`count_findings`)
- Severity distribution (`severity_distribution`)
- Finding list by severity (`filter_findings`)
- Severity subset count from conversation repair (`severity_subset_count`)
- Risk-type breakdown professional workflow
- Count-conflict explanation
- Professional fact follow-ups where findings are rendered:
  - riskiest item
  - triage/fix-first
  - manager summary
  - technical remediation
- Tool-result session adapter for existing `_findings` payloads
- Previous-answer re-render benefits from the canonical `items` payload without a broad rewrite.

## Files changed

- `backend/copilot/canonical_answer.py`
- `backend/copilot/service.py`
- `backend/copilot/session_context.py`
- `backend/copilot/audit.py`
- `tests/_canonical_answer_harness.py`
- `tests/test_canonical_answer_contract.py`
- `tests/test_unified_count_metric_contract.py`
- `tests/test_canonical_answer_session_payload.py`
- `docs/canonical_answer_evidence_contract_report.md`
- `00_Index/Open-Gaps.md`
- `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`

## Tests added

- `tests/test_canonical_answer_contract.py`
- `tests/test_unified_count_metric_contract.py`
- `tests/test_canonical_answer_session_payload.py`

Coverage includes:

- Count answer canonical metric/session payload/no-provider behavior.
- Severity subset counts only requested severities and uses file-level metric.
- Finding list stores shown/total counts and metric.
- Risk-type breakdown stores explicit file-level metric.
- Canonical session payload is safe and does not store raw secret-like values.
- Previous-answer re-render still uses structured payload items.
- Count-conflict explanation cites canonical metric/evidence and avoids selected-finding context.

## Commands run

```powershell
git status
git branch --show-current
git log --oneline -8
python -m unittest tests.test_canonical_answer_contract -v
python -m unittest tests.test_unified_count_metric_contract -v
python -m unittest tests.test_canonical_answer_session_payload -v
python -m compileall backend/copilot
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest tests.test_current_real_conversation_failure_fix -v
python -m unittest tests.test_current_bad_conversation_regression tests.test_aggregate_scope_remediation -v
python -m unittest tests.test_prompt6_selected_finding_teaching tests.test_prompt7_language_lock_final_validator tests.test_previous_answer_rerender -v
python -m unittest discover tests
python -m unittest tests.test_copilot_mvp.CopilotMvpTests.test_no_data_state_returns_exact_fallback -v
python -m compileall backend/copilot
```

## Full test result

Final full discovery:

```text
Ran 639 tests in 53.024s
OK
```

Final compile:

```text
python -m compileall backend/copilot
exit code 0
```

## Remaining limitations

- The canonical contract is now used by the highest-risk factual routes, but not every legacy renderer has been migrated.
- Selected finding/detail routes in deeper planner branches can still be further normalized around `CanonicalAnswer`.
- Artifact/report metadata has reserved metric support but was not broadly rewired beyond existing artifact behavior.
- Existing mojibake in older strings was not cleaned up to avoid unrelated churn.
- No cloud APIs, external dependencies, or runtime shell/Git/file/browser/MCP/code-execution tools were added.
