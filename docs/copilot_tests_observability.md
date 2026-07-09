# DSPM Copilot — Tests and Observability Documentation

## What Priority 5 Covers

Priority 5 adds regression tests, provider-call observability fields, elapsed time breakdowns, and AZ blocklist unit tests to make the DSPM Copilot test-backed, observable, debuggable, and regression-resistant.

---

## Test Files

### `tests/test_conversation_failure_repro.py` (new)

Covers the exact failing transcript scenarios from `docs/claude_conversation_failure_root_cause_report.md`.

**Classes:**

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestAZCompoundRouting` | 3 | AZ compound routes to list+remediation, returns 3 items, returns 3 remediations |
| `TestENCompoundRouting` | 1 | EN compound request also works |
| `TestFollowupRemediation` | 1 | Follow-up "and recommendation" applies to all shown items |
| `TestComplaintAZPath` | 2 | AZ complaint phrases route to apology without LLM |
| `TestAZApologyBlocklist` | 1 | AZ apology never contains blocked phrases |
| `TestLLMCallReduction` | 3 | Simple paths use zero LLM calls |
| `TestAuditLogFields` | 3 | Audit log contains task_type, final_answer_mode, provider flags |
| `TestRequestedLimitPreserved` | 1 | requested_limit preserved across follow-up |
| `TestAZQualityBlocklist` | 6 | AZ translation quality filter rejects blocked phrases, passes valid AZ |
| `TestPlannerRoutingUnit` | 3 | Unit tests for planner routing decisions |
| `TestAuditPrivacy` | 3 | Audit logs do not contain raw secrets |

**Total: 27 tests** (some require FastAPI, some are pure unit tests)

### Existing Test Files

| File | Tests | Priority |
|------|-------|----------|
| `tests/test_conversation_critical_failures.py` | 33 | P1 regression |
| `tests/test_skill_workflow.py` | 58 | P3 regression |
| `tests/test_copilot_mvp.py` | 117 | P2/P3/P4 integration |

---

## Regression Scenarios Covered

1. `mene kritik olan son 3 alerti tapıb nələr etməliyəm de` → routes to list+remediation, returns 3 items with 3 remediations
2. `give me last 3 critical alerts and recommendations` → EN compound also works
3. Follow-up `and recommendation` after list → applies to all shown items, not single item
4. AZ complaint phrases (`bu nə deməkdi`, `anlamırsan`, etc.) → deterministic apology, no LLM
5. AZ apology never contains `Lütfen`, `buraxılıram`, `başa təsir`, etc.
6. Simple paths (`how many critical alerts`, `show critical findings`) → zero LLM calls
7. `list_plus_remediation` → at most one LLM call
8. `requested_limit` preserved across follow-up turns
9. Audit log contains `task_type`, `final_answer_mode`, `provider_planning_called`, `provider_final_called`
10. AZ quality blocklist rejects `Lütfen`, `buraxılıram`, `başa təsir`, mixed Turkish/AZ

---

## Provider-Call Observability Fields

Added to `audit.log_interaction()` in `backend/copilot/audit.py`:

| Field | Type | Description |
|-------|------|-------------|
| `provider_call_count` | `int \| None` | Total LLM provider calls (planning + final) |
| `provider_planning_called` | `bool` | Whether planner LLM was called |
| `provider_final_called` | `bool` | Whether final-answer LLM was called |
| `final_answer_mode` | `str \| None` | e.g. `deterministic_list`, `compound_workflow`, `llm_explanation`, `fallback` |
| `translator_called` | `bool \| None` | Whether AZ translator was called |
| `is_compound` | `bool \| None` | Whether request was compound workflow |
| `workflow_step_count` | `int \| None` | Number of workflow steps |
| `skill_names` | `list[str] \| None` | Skill IDs used in workflow |
| `fallback_used` | `bool \| None` | Whether fallback path was used |
| `error_type` | `str \| None` | Error code if error occurred |

All fields are optional and backwards-compatible — existing audit records remain valid JSON.

---

## Timing Fields

Added to `audit.log_interaction()`:

| Field | Type | Description |
|-------|------|-------------|
| `elapsed_ms_total` | `int \| None` | Total request time in ms |
| `elapsed_ms_planner` | `int \| None` | Time spent in planner LLM call |
| `elapsed_ms_tools` | `int \| None` | Time spent in tool execution |
| `elapsed_ms_workflow` | `int \| None` | Time spent in workflow execution |
| `elapsed_ms_provider_planning` | `int \| None` | Time in provider planning call |
| `elapsed_ms_provider_final` | `int \| None` | Time in provider final-answer call |
| `elapsed_ms_translation` | `int \| None` | Time in AZ translation |
| `elapsed_ms_rendering` | `int \| None` | Time in deterministic rendering |

Timing uses `time.perf_counter()` (monotonic) for precision.

---

## Privacy / Redaction Rules

The `_safe_text()` function in `audit.py` automatically redacts secrets found in audit payloads:

- Detects `password=`, `api_key=`, `apikey=`, `secret=`, `token=` patterns
- Replaces value with `[REDACTED]`
- New observability fields do NOT include raw finding data, raw prompts, or chain-of-thought

**Allowed in audit logs:**
- Detected type names
- Severity levels
- Risk scores
- Count values
- task_type, skill_names, tool_names, final_answer_mode, elapsed_ms

**Never in audit logs:**
- Private key text
- API key values
- Password values
- JWT tokens
- Raw file contents from findings

---

## How to Run Tests

### Run all Priority 5 regression tests:
```bash
python -m unittest tests.test_conversation_failure_repro -v
```

### Run AZ blocklist unit tests only (no FastAPI needed):
```bash
python -m unittest tests.test_conversation_failure_repro.TestAZQualityBlocklist -v
```

### Run privacy redaction tests (no FastAPI needed):
```bash
python -m unittest tests.test_conversation_failure_repro.TestAuditPrivacy -v
```

### Run planner routing unit tests (no FastAPI needed):
```bash
python -m unittest tests.test_conversation_failure_repro.TestPlannerRoutingUnit -v
```

### Run previous priority tests:
```bash
python -m unittest tests.test_conversation_critical_failures -v   # P1
python -m unittest tests.test_skill_workflow -v                   # P3
python -m unittest tests.test_copilot_mvp -v                     # P2/P3/P4
```

### Run compile check:
```bash
python -m compileall backend/copilot
python -m compileall tests
```

### Run static searches:
```bash
grep -r "provider_call_count" backend/copilot tests
grep -r "provider_planning_called" backend/copilot tests
grep -r "provider_final_called" backend/copilot tests
grep -r "translator_called" backend/copilot tests
grep -r "final_answer_mode" backend/copilot tests
grep -r "elapsed_ms" backend/copilot tests
grep -r "workflow_step_count" backend/copilot tests
grep -r "skill_names" backend/copilot tests
```

---

## How to Inspect Audit Logs

Audit logs are stored in `backend/store.py` via the `audit()` function (JSONL format).

To inspect a specific tenant's audit log:
```python
from backend.store import read_audit_log
entries = read_audit_log("tenant-id")
for entry in entries:
    print(entry["conversation_id"], entry.get("task_type"), entry.get("final_answer_mode"),
          entry.get("provider_call_count"), entry.get("elapsed_ms_total"))
```

Key fields to look at for debugging:
- `task_type` — what task was selected
- `final_answer_mode` — whether deterministic or LLM path was used
- `provider_call_count` — how many LLM calls (0 = fully deterministic)
- `elapsed_ms_total` — total request time
- `provider_planning_called` / `provider_final_called` — which LLM calls were made
- `is_compound` / `workflow_step_count` / `skill_names` — workflow details

---

## Remaining Observability Gaps

1. **Per-phase timing is not captured at all audit call sites** — only the workflow, list+remediation, and general paths have timing breakdowns. The artifact, language_switch, and clarification paths still only pass `elapsed_ms_total`.

2. **Provider planning time** (`elapsed_ms_provider_planning`) is not tracked — the planner timing happens inside `plan_request()` which returns a `RoutePlan` with `provider_planning_called` flag, but the actual elapsed time is not captured.

3. **Translation time** (`elapsed_ms_translation`) is not isolated — `_finalize_visible_answer` calls `translate_to_azerbaijani` but the elapsed time of translation alone is not separable from the total rendering time.

4. **Workflow skill-level timing** — individual step timings in `WorkflowResult.steps[].elapsed_ms` exist but are not passed to the audit log.

5. **Error type field** — populated in error responses but not in all error paths.

These gaps are minor and do not prevent debugging of the most common slow-path issues (workflow execution time, LLM call count, deterministic vs LLM path selection).

---

## Files Modified

| File | Change |
|------|--------|
| `backend/copilot/audit.py` | Added 14 new optional fields to `log_interaction()` |
| `backend/copilot/service.py` | Added timing captures; updated 4 audit call sites with new fields |
| `tests/test_conversation_failure_repro.py` | New file with 27 regression tests |
| `docs/copilot_tests_observability.md` | This documentation |

## Files Not Modified (No Changes Needed)

- `backend/copilot/planner.py` — already had `provider_planning_called`
- `backend/copilot/workflow_executor.py` — already had `total_elapsed_ms`, `total_llm_calls`
- `backend/copilot/az_vocabulary.py` — blocklist already existed
- `backend/copilot/llm_client.py` — no changes needed
- `backend/copilot/translator.py` — no changes needed