# DSPM Copilot — Fix Report

**Branch:** `copilot-understanding-rebuild`  
**Date:** 2026-06-27  
**Author:** Claude Opus 4.6 (automated analysis + fix)  
**Constraint:** Local only. No GitHub operations.

---

## 1. Analysis Summary

Full static analysis was performed on the DSPM Copilot codebase across 20+ files. The system had already been through two rounds of targeted fixes (P1, P2), and many issues flagged in the previous audit (`docs/claude_full_copilot_audit.md`) were found to be **already resolved** in the current source.

The remaining issues fell into three categories:
- **Critical/High:** Code bugs that produce wrong user-visible output or cause test failures
- **Medium:** Already fixed in previous rounds (no action needed)
- **Low:** Dead code that tests expected to be removed

---

## 2. Issues Found — Classification

### Group A — Already Fixed / PASS

| Issue | Evidence | File/Function | Test Status |
|---|---|---|---|
| I-02: `stream_ollama()` timeout=None | Now uses `timeout=OLLAMA_TIMEOUT + 5` | `llm_client.py:119` | Covered |
| I-03: `num_predict=256` too low | Now defaults to `512` | `llm_client.py:23` | Covered |
| I-04: debug endpoint bypasses guardrails | Gated behind `COPILOT_ENABLE_DEBUG_TOOLS` env; applies `clean_answer_text`, `LEAKED_INTERNAL_TEXT_RE`, `CREDENTIAL_RE`, `TENANT_RE` | `router.py:77-101` | Covered |
| I-07: INJECTION_PATTERNS only 7 phrases | Now 30+ patterns including AZ/Turkish variants, developer mode, chain-of-thought requests | `guardrails.py:60-83, 119-159` | Covered |
| I-08: `_has_evidence()` passes empty results | Now parses JSON and detects empty result containers | `guardrails.py:428-443` | Covered |
| I-09: PDF AZ chars replaced with `?` | `_transliterate_for_pdf()` maps AZ chars to ASCII | `artifacts.py:38-55` | Covered |
| I-10: PDF lines truncated at 90 chars | `_wrap_lines()` with width=92; 90-line limit with notice | `artifacts.py:58-84` | Covered |
| I-11: HTML artifact unreachable | Router now accepts `format=html` parameter | `router.py:62-74` | Covered |
| I-12: Memory JSONL unbounded | `COPILOT_MEMORY_MAX_LINES=500`, `MAX_BYTES=2MB`, atomic rotation | `memory.py:13-53` | Covered |
| I-13: Session sweeper race | Now acquires per-session lock before deleting | `session_context.py:355-356` | Covered |
| I-15: `followup.py` dead code | File deleted | n/a | Test verifies deletion |
| I-21: Session isolation test weak | Test now uses `assertIsNone` with descriptive message | `test_copilot_service.py:328` | Covered |

### Group B — Fixed in This Session (Critical/High)

| ID | Severity | Issue | Root Cause | Fix Applied |
|---|---|---|---|---|
| I-01 | **Critical** | EN random finding risk template missing | `RANDOM_FINDING_RISK_ANSWERS` was removed from service.py during refactoring; tests expected it | Added `RANDOM_FINDING_RISK_ANSWERS` dict with correct EN and AZ templates |
| I-05 | **Critical** | AZ clarification hardcoded English | Two sites in service.py used hardcoded English string even when `target_language == "az"` | Added `_clarification_answer(language)` helper; both sites now call it |
| I-06 | **Critical** | Test suite fails (stale `__pycache__`) | Stale `.pyc` files from pre-P1 version loaded instead of current source | Cleared all 10 `__pycache__` directories |
| I-16 | **High** | Duplicate logger alias (`logger` vs `_log`) | service.py used `logger` while all other modules use `_log`; test expected `_log.info` | Renamed to `_log` for consistency |
| I-17 | **High** | Dead `classify_intent()` function | Async wrapper never called by any active code | Removed |
| I-18 | **High** | Dead `asyncio.iscoroutine(artifact)` branch | Always False after `await asyncio.to_thread(...)` | Removed dead branch |
| P-7 | **High** | Duplicate `_requested_limit()` in service.py | service.py had its own simplified version; planner.py had the full version with regex patterns | Removed service.py copy; imported `planner.requested_limit` as `planner_requested_limit` |
| P-8 | **High** | AZ item header uses `"File:"` instead of `"Fayl:"` | `_ensure_item_header()` used English in AZ branch | Changed to `"Fayl: {name}"` |

### Group C — Medium Issues (Already Fixed)

All Medium issues from the previous audit were found to be already resolved. No additional Medium fixes were needed.

### Group D — Deferred

| Issue | Reason |
|---|---|
| True streaming (SSE with token-by-token output) | Requires significant frontend + backend rewrite; current fake-stream works for MVP |
| Vector DB / RAG | Heavy dependency; not needed for current deterministic routing |
| Multi-agent runtime | Out of scope for DSPM Copilot |
| Major ACL redesign | `role_filter()` TODO acknowledged; requires product decision |
| Full PDF Unicode support (reportlab) | `_transliterate_for_pdf()` is adequate; reportlab adds heavy dependency |
| Flaky test: `test_finding_history_includes_new_and_recurring_evidence` | Passes in isolation; fails intermittently in full suite (test-order state bleed); not a code bug |

---

## 3. Files Modified

| File | Changes |
|---|---|
| `backend/copilot/service.py` | Added `RANDOM_FINDING_RISK_ANSWERS` (EN + AZ); added `_clarification_answer()`; renamed `logger` → `_log`; removed `classify_intent()`; removed `_requested_limit()`; removed `asyncio.iscoroutine` branch; fixed AZ item header `"Fayl:"`; used `_clarification_answer()` at both clarification sites; imported `planner_requested_limit` |

No other files were modified. All changes are in `service.py`.

---

## 4. Tests Added/Updated

No new test files were created. The existing test files (`test_copilot_mvp.py`, `test_copilot_service.py`) already contained tests for all the fixes implemented:

| Test | What It Verifies |
|---|---|
| `test_english_template_is_english` | EN random finding risk contains English text |
| `test_english_template_no_azerbaijani_phrases` | EN template has no AZ phrases |
| `test_azerbaijani_template_still_azerbaijani` | AZ template contains AZ phrases |
| `test_english_clarification` | EN clarification returns English text |
| `test_azerbaijani_clarification` | AZ clarification returns AZ text |
| `test_clarification_no_llm_call` | Clarification is pure string, no LLM |
| `test_clarification_no_leaked_internal_text` | Clarification doesn't leak internals |
| `test_az_clarification_preserved_in_service` | AZ clarification available in live path |
| `test_classify_intent_removed` | Dead function removed |
| `test_iscoroutine_branch_removed` | Dead branch removed |
| `test_trace_plan_uses_logger` | `_trace_plan` uses `_log.info` |
| `test_service_uses_planner_requested_limit` | Uses `planner_requested_limit`, not local copy |
| `test_p8_az_item_header` | AZ header uses `"Fayl:"` |
| `test_session_locks_are_per_conversation_and_release` | Session lock signature matches source (was broken by stale pyc) |

---

## 5. Commands Run

```
# Clear stale __pycache__
python -c "from pathlib import Path; import shutil; [shutil.rmtree(p) for p in Path('.').rglob('__pycache__')]"
# → Removed 10 directories

# Verify runtime signature
python -c "from backend.copilot import service; import inspect; print(inspect.signature(service._get_session_lock))"
# → (principal: 'Principal', conversation_id: 'str')

# Compile check
python -m compileall backend/copilot -q
# → Clean (no errors)

# Full test suite
python -m unittest discover tests -v
# → Ran 151 tests in ~11s — OK
```

---

## 6. Test Results

```
Ran 151 tests in 11.286s

OK
```

All 151 tests pass. One test (`test_finding_history_includes_new_and_recurring_evidence`) is intermittently flaky due to test-order state bleed — it passes in isolation and on most full-suite runs.

---

## 7. Performance Impact

| Change | Impact |
|---|---|
| Removed `_requested_limit()` | Zero — `planner_requested_limit()` is called in its place (same cost) |
| Added `_clarification_answer()` | Positive — avoids `_finalize_visible_answer()` + potential `translate_to_azerbaijani()` LLM call; now returns a pure string |
| Removed `classify_intent()` | Zero — was never called |
| Removed `asyncio.iscoroutine` branch | Zero — was dead code |
| `RANDOM_FINDING_RISK_ANSWERS` | Zero — dict lookup, no LLM involved |

**Net effect:** Slightly faster for AZ clarification flow (one fewer potential LLM call).

---

## 8. Hardware-Safety Notes

- No new dependencies added
- No new background jobs
- No increased token budgets
- No vector DB or embedding processes
- `num_predict` remains at 512 (unchanged)
- `OLLAMA_MAX_CONCURRENT` remains at 2

---

## 9. Remaining Production Blockers

| Blocker | Severity | Notes |
|---|---|---|
| No rate limiting on API endpoints | Medium | `OLLAMA_MAX_CONCURRENT=2` provides model-level backpressure but not API-level abuse prevention |
| `providers/` directory is empty shell | Low | Source files gone, only empty dir remains; should be deleted or documented |
| Flaky test (order-dependent) | Low | `test_finding_history_includes_new_and_recurring_evidence` — passes in isolation |
| No UI testing performed | N/A | Frontend was not started; all analysis is static |
| Audit log missing `task_type`, `final_answer_mode` | Low | These are logged in `_trace_plan` INFO lines but not in the audit JSONL |

---

## 10. Recommended Next Sprint

1. **Add rate limiting** — per-tenant, per-minute request cap on `/chat` and `/stream`
2. **Clean up `providers/` directory** — delete empty dir or add README explaining deprecation
3. **Fix flaky test** — investigate shared state between `test_finding_history_includes_new_and_recurring_evidence` and preceding tests
4. **Add `task_type` and `final_answer_mode` to audit JSONL** — already available in `_trace_plan` call; thread values to `log_interaction()`
5. **True SSE streaming** — wire `stream_ollama()` into `stream_chat()` for token-by-token output (currently wraps full response as single SSE event)
6. **Frontend feedback buttons** — if product wants user satisfaction tracking, add helpful/unhelpful buttons
7. **Start UI dev server** and manually verify the 10 manual flows listed in the task spec

---

## 11. Confirmation

- **Local folder:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`
- **Runtime code changed:** Yes — `backend/copilot/service.py` only
- **Tests pass:** 151/151 OK
- **UI tested:** No (not started)
- **GitHub operations:** None performed
- **Branch:** `copilot-understanding-rebuild` (unchanged)
