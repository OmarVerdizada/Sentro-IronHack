# DSPM Copilot Safe Upgrade Plan

## Phase 2: Safe Upgrade Plan

**Date:** 2026-06-27
**Project:** DSPM Copilot Product Upgrade
**Based on:** `docs/internal_system_analysis.md`

---

## A. Safe Immediate Improvements

These changes are low-risk and testable. They preserve existing functionality while making the copilot faster.

### Improvement 1: Add `random_finding_risk` to _HEURISTIC_TRUSTED_TASKS

**File:** `backend/copilot/planner.py:535-563`

**Problem:** `random_finding_risk` task already has dedicated deterministic code (`_deterministic_random_finding_risk_answer`) but still triggers LLM planning.

**Change:**
```python
_HEURISTIC_TRUSTED_TASKS = {
    # ... existing tasks ...
    "random_finding_risk",  # ADD THIS
}
```

**Verification:** `test_random_finding_risk_bypasses_llm` should pass without mock call_ollama

---

### Improvement 2: Optimize `generate_selected_item_answer` to use deterministic path first

**File:** `backend/copilot/service.py:798-814`

**Problem:** Always calls LLM even when deterministic answer exists and is sufficient.

**Change:**
```python
async def generate_selected_item_answer(...) -> tuple[str, bool]:
    # First try deterministic path
    deterministic = _ensure_structured_evidence_block(
        _deterministic_item_answer(tool_result, "en", plan.task_type),
        tool_result
    )
    # Quick quality check
    if not is_bad_visible_answer(deterministic, "en"):
        return deterministic, False
    # Only call LLM if deterministic fails quality
    try:
        answer = await asyncio.wait_for(
            _call_ollama_with_language_retry(...),
            timeout=SELECTED_ANSWER_TIMEOUT_SECONDS,
        )
        # Validate LLM answer
        answer = clean_language_boilerplate(clean_answer_text(answer), "en")
        if answer == fallback_answer("en") or is_bad_visible_answer(answer, "en") or _looks_like_full_critical_list(answer):
            return _ensure_structured_evidence_block(_deterministic_item_answer(tool_result, "en", plan.task_type), tool_result), False
        return _ensure_structured_evidence_block(_ensure_item_header(answer, tool_result, "en"), tool_result), True
    except (LLMError, TimeoutError, asyncio.TimeoutError):
        return _ensure_structured_evidence_block(_raw_evidence_fallback([tool_result], plan.task_type), tool_result), False
```

**Verification:** `test_selected_item_uses_deterministic_when_appropriate` should pass

---

### Improvement 3: Optimize translation pipeline to skip unnecessary calls

**File:** `backend/copilot/service.py:784-795`

**Problem:** Every Azerbaijani answer goes through translation even when already good AZ.

**Change:**
```python
async def _finalize_visible_answer(canonical_answer: str, target_language: str) -> str:
    cleaned = clean_language_boilerplate(clean_answer_text(canonical_answer), "en") or fallback_answer("en")
    if target_language == "az":
        # Skip translation if already valid AZ
        if not is_bad_visible_answer(cleaned, "az"):
            return cleaned
        try:
            translated = await translate_to_azerbaijani(cleaned, provider=call_ollama)
            translated_cleaned = clean_answer_text(translated) or cleaned
            if is_bad_visible_answer(translated_cleaned, "az"):
                return cleaned
            return translated_cleaned
        except Exception:
            return cleaned
    return cleaned
```

**Verification:** `test_az_answer_not_translated_when_already_good` should pass

---

### Improvement 4: Make `language_switch` fully deterministic (no LLM)

**File:** `backend/copilot/planner.py:282-286`

**Problem:** `language_switch` has `requires_llm_final_answer=True` but no LLM needed.

**Change:**
```python
elif any(phrase in text for phrase in (...language_switch_phrases...)):
    task = "language_switch"
    intent = "language_switch"
    requires_evidence = False
    requires_final = False  # CHANGED from True
    source = "none"  # CHANGED from "current_session"
```

**Also update service.py:980-987** to not call `_finalize_visible_answer` with LLM:
```python
if plan.task_type == "language_switch":
    answer = _deterministic_language_switch_response(target_language)
    # No LLM call needed, no translation needed
```

**Verification:** `test_language_switch_deterministic` should pass without mock call_ollama

---

### Improvement 5: Add trace fields for better observability

**File:** `backend/copilot/audit.py`

**Add to log_interaction:**
- `task_type` field
- `command_name` field (if command used)
- `skill_name` field (if skill used)

**Verification:** `test_audit_log_has_task_type_field` should pass

---

### Improvement 6: Add deterministic fallback for LLM timeouts

**File:** `backend/copilot/service.py:817-837`

**Problem:** `generate_answer` falls back to `fallback_answer("en")` on LLM error, losing evidence.

**Change:**
```python
async def generate_answer(...) -> str:
    if not tool_results:
        return fallback_answer("en")
    # ... existing context building ...
    try:
        canonical_metadata = _metadata_with_answer_language(metadata, "en")
        messages = build_answer_messages(message, context, history, canonical_metadata)
        return await _call_ollama_with_language_retry(messages, canonical_metadata)
    except LLMError:
        # Use evidence-based fallback instead of generic
        rendered = _raw_evidence_fallback(tool_results)
        return rendered if rendered else fallback_answer("en")
```

**Verification:** `test_timeout_uses_evidence_fallback` should pass

---

## B. Medium Improvements

These are contained and safe if implemented carefully.

### Improvement 7: Add command registry for shortcuts

**Files:** Create `backend/copilot/commands.py`, modify `service.py`

**Commands to support:**
- `/help` → capability_help
- `/status` → status check (deterministic)
- `/capabilities` → capability_help
- `/latest-scan` → scan_summary
- `/summary` → scan_summary
- `/critical` → critical_findings_list (limit 5)
- `/high` → high findings list
- `/remediation` → remediation_advice
- `/report` → artifact_export

**Implementation:**
```python
# backend/copilot/commands.py
from dataclasses import dataclass
from typing import Literal

CommandName = Literal["help", "status", "capabilities", "latest-scan", "summary",
                       "critical", "high", "medium", "remediation", "report"]

@dataclass(frozen=True)
class Command:
    name: CommandName
    aliases: tuple[str, ...]
    task_type: str
    requires_evidence: bool

COMMAND_REGISTRY: dict[str, Command] = {
    "/help": Command("help", ("/help", "/commands"), "capability_help", False),
    "/status": Command("status", ("/status", "/working"), "status_check", False),
    "/capabilities": Command("capabilities", ("/capabilities", "/skills"), "capability_help", False),
    "/latest-scan": Command("latest-scan", ("/latest-scan", "/scan"), "scan_summary", True),
    "/summary": Command("summary", ("/summary", "/dash"), "scan_summary", True),
    "/critical": Command("critical", ("/critical", "/alerts"), "critical_findings_list", True),
    "/high": Command("high", ("/high",), "high_findings_list", True),
    "/remediation": Command("remediation", ("/remediation", "/fix"), "remediation_advice", True),
    "/report": Command("report", ("/report", "/export"), "artifact_export", True),
}

def parse_command(message: str) -> tuple[Command | None, str]:
    """Returns (command, remaining_message)"""
    stripped = message.strip()
    for cmd, command in COMMAND_REGISTRY.items():
        if stripped == cmd or stripped.startswith(cmd + " "):
            remaining = stripped[len(cmd):].strip()
            return command, remaining
    return None, message
```

**Verification:** `test_command_registry_dispatch` should pass

---

### Improvement 8: Organize existing skills into formal registry

**Files:** `backend/copilot/skills/__init__.py`

**Current structure already exists:**
- `skills/compliance.py` - compliance_mapping
- `skills/scan_summary.py` - severity_distribution
- `skills/scan_comparison.py` - compare_scans, finding_history, remediation_status

**Make explicit:**
```python
# backend/copilot/skills/__init__.py

from backend.copilot.skills.compliance import compliance_mapping
from backend.copilot.skills.scan_summary import severity_distribution
from backend.copilot.skills.scan_comparison import compare_recent_scans, finding_history, remediation_status

SKILL_REGISTRY = {
    "compliance_mapping": compliance_mapping,
    "severity_distribution": severity_distribution,
    "scan_comparison": compare_recent_scans,
    "finding_history": finding_history,
    "remediation_status": remediation_status,
}

__all__ = ["SKILL_REGISTRY", "compliance_mapping", "severity_distribution",
           "compare_recent_scans", "finding_history", "remediation_status"]
```

---

### Improvement 9: Deterministic `scan_summary` path

**File:** `backend/copilot/service.py`

**Problem:** `scan_summary` is in _HEURISTIC_TRUSTED_TASKS but still calls LLM for final answer.

**Current flow:** Task type determined heuristically, but then `generate_answer()` is called which uses LLM.

**Better flow:** Check if we can use `get_executive_dashboard` tool and render deterministically:

```python
if plan.task_type == "scan_summary":
    tool_result = await tools.get_executive_dashboard(principal)
    payload = _payload(tool_result)
    canonical_answer = _render_scan_summary(payload)
    # No LLM needed if we have dashboard data
```

**Verification:** `test_scan_summary_deterministic` should pass without mock call_ollama

---

## C. Deferred Items

**DO NOT IMPLEMENT in this task:**

1. **pgvector/RAG** - Heavy vector DB, not needed for deterministic queries
2. **External MCP integration** - Security review required
3. **Multi-agent runtime** - Heavy compute, defeats "faster" goal
4. **Plugin marketplace** - Over-engineering, security risk
5. **Heavy embedding jobs** - Hardware pressure
6. **Autonomous background agents** - Heavy compute
7. **Shell/file execution tools** - Security risk
8. **Web browsing** - Not DSPM scope
9. **Remote sessions** - Over-engineering
10. **Voice mode** - Not requested

---

## Implementation Order

1. **Phase A (Immediate, 1-2 hours):**
   - Improvement 1: Add `random_finding_risk` to trusted set
   - Improvement 4: Make language_switch deterministic
   - Improvement 6: Add evidence-based fallback

2. **Phase B (Safe, 2-3 hours):**
   - Improvement 2: Optimize generate_selected_item_answer
   - Improvement 3: Optimize translation pipeline
   - Improvement 5: Add audit trace fields

3. **Phase C (Medium, 2-4 hours):**
   - Improvement 7: Command registry
   - Improvement 8: Formal skill registry
   - Improvement 9: Deterministic scan_summary

4. **Phase D (Testing, 2-3 hours):**
   - Add tests for all improvements
   - Run full test suite
   - Verify no regressions

---

## Files to Modify

| File | Changes |
|------|---------|
| `backend/copilot/planner.py` | Add `random_finding_risk` to trusted set, make language_switch deterministic |
| `backend/copilot/service.py` | Optimize selected_item_answer, optimize translation, improve fallback, add command parsing |
| `backend/copilot/audit.py` | Add trace fields (task_type, command_name, skill_name) |
| `backend/copilot/commands.py` | **CREATE** - command registry |
| `backend/copilot/skills/__init__.py` | Add explicit SKILL_REGISTRY |
| `tests/test_copilot_mvp.py` | Add tests for all improvements |

---

## Testing Strategy

### Unit Tests (mock Ollama)
1. `test_random_finding_risk_bypasses_llm` - verify no LLM call
2. `test_language_switch_deterministic` - verify no LLM call
3. `test_selected_item_uses_deterministic_when_appropriate` - verify fallback
4. `test_az_answer_not_translated_when_already_good` - verify skip
5. `test_command_registry_dispatch` - verify command parsing
6. `test_audit_log_has_task_type_field` - verify new field
7. `test_timeout_uses_evidence_fallback` - verify fallback behavior

### Integration Tests
1. `test_end_to_end_random_finding` - no LLM, deterministic answer
2. `test_end_to_end_az_greeting` - no LLM, fast response
3. `test_end_to_end_command_help` - command works

---

## Acceptance Criteria

1. Greetings (`salam`, `işləyirsən hal hazırda?`) bypass LLM - instant response
2. `random_finding_risk` tasks bypass LLM planning
3. `language_switch` is fully deterministic
4. Azerbaijani answers skip translation when already valid
5. Selected item tasks use deterministic path first
6. Timeout fallback returns evidence-based answer, not generic
7. Command registry works for `/help`, `/status`, `/capabilities`
8. Audit logs include task_type field
9. All new tests pass
10. Existing tests still pass
11. No new heavy dependencies added
12. No generic coding-agent powers added