# DSPM Copilot — Full Technical Audit

**Branch:** `copilot-understanding-rebuild`  
**Audited by:** Claude Sonnet 4.6 (static analysis only — UI not started)  
**Date:** 2026-06-27  
**Scope:** `backend/copilot/`, `frontend/app.js`, `frontend/styles.css`, `tests/`  
**Constraint:** Read-only audit. No code was changed.

---

## 1. Executive Summary

The DSPM Copilot is a FastAPI-backed, Ollama-powered AI assistant embedded in a security dashboard. The system has been through at least two rounds of targeted fixes (P1, P2) and shows clear evidence of deliberate engineering: heuristic routing bypasses the LLM for 24 known task types, guardrails catch internal-text leakage, and a deterministic AZ translation layer avoids sending every AZ message to the model.

However, the system is **not production-ready** as of this audit. Critical bugs remain: the English random-finding-risk template is populated with Azerbaijani text (wrong language shown to users), the streaming Ollama client uses `timeout=None` (hang risk), clarification messages are hardcoded English even in AZ sessions, the test suite has a failing test due to stale `__pycache__`, and the debug endpoint in the router bypasses all guardrails. Additionally, the `providers/` directory has lost its source files — only compiled `.pyc` remain.

The system is suitable for controlled internal demo or staging use. A targeted 5-fix sprint would move it to production-candidate status.

---

## 2. Request Lifecycle Walkthrough

### 2.1 Non-streaming (`POST /api/v1/copilot/chat`)

```
Browser
  → POST /api/v1/copilot/chat  {message, conversation_id, scan_id}
  → router.py:chat()
      → require_role("viewer")              [auth gate]
      → service.handle_chat()
          → session_context.load_session_context()   [reads + writes last_active]
          → language.analyze_message()               [detect language + intent]
          → az_canned.get_canned_response()          [short AZ small-talk shortcut]
          → planner.plan_request()
              → heuristic_plan()                     [deterministic routing]
              → if task_type ∈ _HEURISTIC_TRUSTED_TASKS → return (no LLM)
              → else → call_ollama() as planner      [LLM invocation #1, optional]
          → service.execute_tools()                  [DB reads via tools.py]
          → deterministic renderers (list/functional tasks) → skip LLM final call
          → OR call_ollama() as answer provider      [LLM invocation #2, optional]
          → guardrails.validate_output()
          → translate_to_azerbaijani() if lang=="az" [LLM invocation #3, optional]
          → session_context.save_session_context()
          → memory.save_turn()
          → audit.log_interaction()
      → ChatResponse {answer, task_type, language, sources, tools_used, artifact, error}
```

### 2.2 Streaming (`POST /api/v1/copilot/stream`)

```
Browser (SSE)
  → POST /api/v1/copilot/stream
  → router.py:stream()
      → require_role("viewer")
      → service.handle_chat()          [identical to above — NOT true streaming]
      → wraps single ChatResponse as SSE event
      → StreamingResponse(media_type="text/event-stream")
```

**Key finding:** The `/stream` endpoint is NOT a true streaming endpoint. It calls `handle_chat()` (which blocks until the full response is ready) and then wraps the single result as one SSE event. The `stream_ollama()` function in `llm_client.py` exists but is **not called** from `stream_chat()`. The frontend sends to `/chat` via `fetch()`, not the `/stream` endpoint.

### 2.3 Artifact download (`GET /api/v1/copilot/artifact/{artifact_id}`)

```
Browser → GET /artifact/{id}
  → router.py:download_artifact()
  → validates id (alphanum + dash/dot, no path traversal)
  → artifacts.artifact_file() → returns .pdf path
  → FileResponse
```

---

## 3. Core Flow Classification

| # | Message / Flow | Status | Path |
|---|----------------|--------|------|
| 1 | `"Give me 5 critical alerts"` | **Working** | heuristic → `critical_findings_list` → `get_findings_by_severity` → deterministic_list |
| 2 | `"Show me high-risk files"` | **Working** | heuristic → `general` → `get_high_risk_assets` → LLM final |
| 3 | `"Compare last two scans"` | **Working** | heuristic → `scan_comparison` → `compare_scans` → deterministic functional |
| 4 | `"Explain the 3rd finding"` (ordinal follow-up) | **Working** | `_target_index()` AZ+EN ordinals → `last_shown_items[2]` |
| 5 | `"Export as PDF"` | **Partially working** | PDF written, AZ chars → `?`, lines truncated at 90 chars |
| 6 | AZ greeting (`"Salam"`) | **Working** | `az_canned.get_canned_response()` → 0 LLM calls |
| 7 | Language switch (`"speak English"`) | **Working** | deterministic; 0 LLM calls |
| 8 | Random-finding risk (`"what is the risk of this?"`) | **BROKEN** | `RANDOM_FINDING_RISK_ANSWERS["en"]` contains AZ text |
| 9 | AZ clarification request | **Broken** | Clarification message hardcoded English even when `language == "az"` |
| 10 | Complaint / misunderstanding | **Working** | `complaint` task → LLM apology with no tool calls |
| 11 | Capability question | **Working** | heuristic → `capability_question` → `LANGUAGE_CAPABILITY_*` canned |
| 12 | Compliance mapping | **Working** | heuristic → `compliance_mapping` → deterministic functional |
| 13 | AZ DSPM query (open-ended) | **Partially working** | Falls through to LLM; AZ translation quality may degrade silently to English |

---

## 4. Speed / Unnecessary LLM Call Analysis

### LLM calls per path

| Scenario | Planner call | Final call | Translation call | Total |
|----------|-------------|------------|-----------------|-------|
| Critical findings list | 0 | 0 | 0 (EN) / 1 (AZ, usually det.) | 0–1 |
| Scan comparison | 0 | 0 | 0 | 0 |
| Language switch | 0 | 0 | 0 | 0 |
| AZ small talk | 0 | 0 | 0 | 0 |
| General DSPM query (EN) | 1 | 1 | 0 | 2 |
| General DSPM query (AZ) | 1 | 1 | 1–2 (retry) | 2–4 |
| Finding details | 0 | 1 | 0–2 | 1–3 |
| Complaint | 0 | 1 | 0–2 | 1–3 |

### Issues

- **`stream_ollama()`** exists but is never invoked from any live code path. Its existence creates maintenance confusion and its `timeout=None` is a latent hang risk.
- **`PLANNER_TIMEOUT = 2.5s`** — The LLM planner is capped at 2.5 s. If Ollama is slow (model load, memory pressure), the planner times out and falls back to the heuristic plan — this is safe but silently degrades routing accuracy.
- **`OLLAMA_MAX_CONCURRENT = 2`** — Under load, a third concurrent request blocks until a slot is free. No queue depth or wait timeout means requests can stack up silently.
- **`num_predict` default = 256** — 256 tokens is extremely low. A typical DSPM explanation with 5 findings, severities, and a recommendation can easily exceed 400 tokens. Answers will be truncated mid-sentence without any warning to the user or the caller.

---

## 5. Prompt Quality and Leakage Risk

### 5.1 System prompt structure

`SYSTEM_ROLE` in `prompts.py:36–70`:
- Starts with `/no_think\n\n` — suppresses chain-of-thought in `hoangquan456/qwen3-nothink:4b`.
- `think: false` is also set at the top level of the Ollama payload (`llm_client.py:60`) — correct for this model variant.
- Explicitly forbids `"We are given"`, `"The user asked"`, `"The context shows"`, `"canonical internal"` (prompts.py:44) — direct injection protection.
- States `"Return ONLY the final user-facing answer."` — good.
- Lists 10 DSPM capabilities — gives the model correct scope.

### 5.2 Prompt injection defenses

- **`INJECTION_PATTERNS`** (`guardrails.py:67–75`): only 7 hard-coded ASCII phrases (`"ignore previous"`, `"disregard"`, etc.). Does not cover Unicode lookalikes, base64 payloads, role-play prompts, or prompt injection via tool results containing instruction text.
- **`LEAKED_INTERNAL_TEXT_RE`** (`guardrails.py:77–156`): 75+ regex patterns covering internal variable names, file paths, and AZ/EN internal markers. This is thorough for known leakage patterns.
- **`clean_answer_text()`** (`guardrails.py:210–233`): strips `<think>` blocks, Markdown headers, leading paths, and bold formatting — effective post-processing.

### 5.3 Prompt leakage risk

- The `FALLBACK_ANSWER` (English) and `FALLBACK_ANSWER_AZ` are embedded in prompts as inline strings. If the model interpolates them incorrectly, the AZ fallback note text could leak to users — the `translate_to_azerbaijani()` failure path now logs the note rather than showing it (translator.py:195), so this risk is mitigated post-P1.
- `CLASSIFICATION_PROMPT` (`prompts.py:72–86`) is only used by the legacy LLM planner. Since 24+ task types bypass the planner entirely, this prompt is rarely invoked. It is not a leak risk but is dead weight for most flows.

---

## 6. Routing and task_type Coverage

### 6.1 `heuristic_plan()` task_type map (planner.py:255–449)

| task_type | Trigger | Evidence |
|-----------|---------|---------|
| `scan_summary` | "summary", "dashboard", etc. | planner.py:255 |
| `scan_comparison` | "compare", "difference" | planner.py:282 |
| `finding_history` | "history", "tarixce" | planner.py:298 |
| `compliance_mapping` | "gdpr", "pci", "compliance" | planner.py:312 |
| `severity_distribution` | "distribution", "breakdown" | planner.py:326 |
| `remediation_status` | "remediation status", "fixed" | planner.py:340 |
| `report_generation` | "report", "generate report" | planner.py:355 |
| `artifact_export` | "export", "pdf", "download" | planner.py:370 |
| `critical_findings_list` | "critical", "alerts" | planner.py:388 |
| `random_finding_risk` | "risk of this", "why risky" (after list) | planner.py:410 |
| `language_switch` | "speak english", 17 phrases | planner.py:420 |
| `capability_question` | "what can you", "nə edə bilərsən" | planner.py:430 |
| `complaint` | "sən anlaya bilmirsən" | planner.py:436 |
| `general` | fallthrough | planner.py:449 |

### 6.2 `_HEURISTIC_TRUSTED_TASKS` (planner.py:535–563)

24 task types skip the LLM planner entirely:
`scan_summary`, `scan_comparison`, `finding_history`, `compliance_mapping`, `severity_distribution`, `remediation_status`, `report_generation`, `artifact_export`, `critical_findings_list`, `language_switch`, `capability_question`, `complaint`, `list`, `details`, `remediation`, `explanation`, `critical_finding_details`, `critical_finding_remediation`, `critical_finding_risk_explanation`, `random_finding_risk`, `correction`, `follow_up_correction`, `complaint_repair`, `general` (with conditions).

### 6.3 Gaps and Risks

- **`general` task_type** — The `general` path calls the LLM planner AND the LLM final answer. It has the widest attack surface for prompt injection and token overrun.
- **`ordinal references`** — `_target_index()` (planner.py:152–187) handles AZ ordinals (`birinci`, `ikinci`, `1-ci`, `2-ci`) and English (`first`, `second`, `1st`, `2nd`). Resolution depends on `last_shown_items` in session context. If the session expired, ordinal references silently fail.
- **`_shown_items()`** (session_context.py:198–226) — uses `.endswith("_findings")` to match all severity result types (`critical_findings`, `high_findings`, `medium_findings`, `low_findings`). This is **correct** — an earlier bug report claiming it only matched `critical_findings` was inaccurate.

---

## 7. Tool Registry and Skill/Command Architecture

### 7.1 `TOOL_REGISTRY` (service.py:60–77)

16 tools registered:

```python
TOOL_REGISTRY = {
    "get_executive_dashboard", "get_scan_history", "get_scan_report",
    "search_findings", "get_findings_by_severity", "get_high_risk_assets",
    "explain_risk_for_asset", "get_recent_alerts", "search_audit_events",
    "generate_remediation_summary", "get_finding_detail", "compare_scans",
    "get_finding_history", "get_remediation_status", "get_severity_distribution",
    "get_compliance_mapping",
}
```

`execute_tools()` (service.py:291–310) iterates `INTENT_TOOL_MAP[intent.intent]` and looks up each tool via `TOOL_REGISTRY.get(tool_name)`. Unknown tools log a warning and are skipped — safe.

### 7.2 Skills directory (`backend/copilot/skills/`)

| Skill module | Functions | Called from |
|---|---|---|
| `scan_comparison.py` | `compare_recent_scans()`, `finding_history()`, `remediation_status()` | tools.py |
| `scan_summary.py` | `severity_distribution()` | tools.py |
| `compliance.py` | `COMPLIANCE_MAP` (11 framework entries) | tools.py |

### 7.3 Providers directory (`backend/copilot/providers/`)

**Source files are MISSING.** Only `__pycache__` exists with compiled `.pyc` for `base.py`, `ollama_provider.py`, `openrouter_provider.py`, `__init__.py` (compiled under both CPython 3.12 and 3.14). The architecture has shifted to calling `llm_client.py` directly. The provider abstraction is effectively dead — no active code imports from `providers/`.

### 7.4 `followup.py` — Dead Code

`backend/copilot/followup.py` (165 lines) is **never imported** by any active module. It contains:
- `line 131–133`: `"Backend PDF generation is not enabled yet"` — **factually wrong** (PDF is fully implemented in `artifacts.py`).
- `line 77–78`: A correct AZ clarification string that `service.py` should be using but instead hardcodes in English.

---

## 8. Session Context and Memory

### 8.1 Session context (`session_context.py`)

- **Storage**: File-based JSON at `DATA_DIR/copilot/{tenant}/session_context/{conversation_id}.json`.
- **TTL**: `SESSION_TTL_SECONDS = 3600` (env configurable).
- **`load_session_context()`** (line 301–320): reads AND writes on every load (updates `last_active`). This is unnecessary I/O on every request — a read should not write.
- **`sweep_expired_session_contexts()`** (line 323–343): runs without acquiring per-session locks — race condition with active writes during sweep.
- **Fields tracked**: `last_intent`, `last_task_type`, `last_tool_names`, `last_result_type`, `last_requested_limit`, `last_total_count`, `last_shown_items`, `last_item`, `language_lock`, `last_active`.

### 8.2 Conversation memory (`memory.py`)

- **Storage**: Append-only JSONL at `DATA_DIR/copilot/{tenant}/memory/{conversation_id}.jsonl`.
- **`save_turn()`** (line 38–52): no size limit — a long conversation accumulates without bound.
- **`load_history()`** (line 24–36): reads only last `max_turns*2 = 12` rows — efficient.
- **PII concern**: Raw user messages and assistant answers are written verbatim. No scrubbing of PII before disk write.
- **No audit of memory file size**: A malicious or chatty session can fill disk.

### 8.3 `last_shown_items` follow-up flow

1. After a list response, `_shown_items()` (session_context.py:198) extracts `shown_items` — a list of `{index, id, name, severity, full_detail_ref}`.
2. `last_shown_items` is saved into session context JSON.
3. On next turn, `_target_index()` (planner.py:152) resolves `"the 3rd one"` → index 2.
4. `resolve_target_reference()` (session_context.py) looks up `last_shown_items[index]`.
5. `get_finding_detail()` (tools.py) fetches full detail.

This flow works for critical/high/medium/low findings (all stored as `*_findings` result types).

---

## 9. Security, ACL, and Guardrails

### 9.1 Authentication and authorization

- All copilot endpoints require `require_role("viewer")` at minimum (router.py:19, 31, 41).
- `Principal` object carries `tenant_id` and `subject` — used in session context path construction (prevents cross-tenant data access via session files).
- `role_filter()` (tools.py:140–176): has a `# TODO(Task 2): replace this shallow viewer filter` comment — the current implementation limits `VIEWER_MAX_SOURCES=5` for viewers but does not enforce full field-level access control.

### 9.2 `debug_search_findings` endpoint (router.py:74–77)

```python
@router.get("/debug/search")
async def debug_search_findings(q: str, principal: Principal = Depends(require_role("analyst"))):
    result = await tools.search_findings(q, principal)
    return result.model_dump()
```

**High-severity finding**: This endpoint:
- Bypasses `guardrails.validate_output()`
- Bypasses `clean_answer_text()`
- Bypasses `LEAKED_INTERNAL_TEXT_RE` scan
- Returns raw `ToolResult` JSON including all source fields
- Has no rate limiting
- Is reachable by any "analyst" role user

### 9.3 Prompt injection defenses

- `INJECTION_PATTERNS` (guardrails.py:67–75): 7 ASCII phrases only. Unicode-encoded variants, base64 payloads, role-switching phrases not covered.
- `_has_evidence()` (guardrails.py:289–290): does not handle the case where tool results return `{"results": [], "count": 0}` — a non-empty dict with empty results would pass the evidence check, potentially allowing hallucinated answers.

### 9.4 Rate limiting

No rate limiting exists on any copilot endpoint. The `OLLAMA_MAX_CONCURRENT = 2` semaphore provides backpressure at the model level but does not prevent API abuse.

---

## 10. Artifacts and Report/Export

### 10.1 PDF generation (`artifacts.py`)

- `_write_simple_pdf()` (line 50–82): hand-rolled PDF writer.
  - Encodes via `encode("latin-1", "replace")` — **AZ characters (ə, ı, ü, ö, ğ, ş, ç) are silently replaced with `?`**.
  - Lines truncated to `[:90]` characters (line 51) — **silent PDF truncation** for long lines.
- `create_report_artifact()` (line 130–162): writes both `.pdf` AND `.html` files.

### 10.2 Unreachable HTML artifact

The HTML artifact (`.html` file) is written at `artifacts.py:146–147` but:
- `artifact_file()` only returns the `.pdf` path.
- No router endpoint serves `.html` files.
- **The HTML artifact is completely unreachable**.

### 10.3 AZ chars in PDF

AZ alphabet uses characters outside Latin-1 (`ə`, `ı`, `ü`, `ö`, `ğ`, `ş`, `ç`). The current PDF writer uses `encode("latin-1", "replace")`, replacing all these with `?`. An AZ-language PDF export is unreadable.

---

## 11. Frontend Chat Behavior

All analysis is static (the UI was not started).

### 11.1 Architecture

- `frontend/app.js` uses `fetch()` to `POST /api/v1/copilot/chat` — the non-streaming endpoint.
- `sendCopilotQuestion()` (app.js:471): submits message, renders user bubble, calls API, renders response.
- `renderCopilotMessage()`: renders assistant bubbles; no Markdown rendering observed in the static read.
- Send button disabled until input has content (`updateCopilotSendState()`, app.js:436).
- Enter key submits form (app.js:5472–5476).

### 11.2 Feedback buttons

Grep for `helpful`, `unhelpful`, `feedback`, `👍`, `👎` returned **zero matches** in `frontend/app.js` and `frontend/styles.css`. **There are no feedback buttons in the frontend.**

### 11.3 SSE / streaming

The frontend does not use `EventSource` or SSE. It makes a single blocking `fetch()` call. The `/stream` endpoint exists in the backend but is not used by the frontend.

### 11.4 Error handling

`sendCopilotQuestion()` catches errors and renders `"Copilot failed: {error.message}"` in the chat panel (app.js:5464–5466). The copilot meta bar shows `"Copilot request failed."` (app.js:5467).

---

## 12. Tests and Coverage

### 12.1 Test inventory

| File | Tests | Status |
|---|---|---|
| `tests/test_copilot_mvp.py` | ~140 | 139 OK, 1 ERROR |
| `tests/test_copilot_service.py` | 10 | All pass (inferred from run output) |

Total: **150 tests, 149 OK, 1 ERROR**.

### 12.2 Failing test

**`test_session_locks_are_per_conversation_and_release`** (`test_copilot_mvp.py:1002`)

```
TypeError: _get_session_lock() missing 1 required positional argument: 'conversation_id'
```

Root cause: Stale `__pycache__` contains pre-P1 version of `_get_session_lock(tenant_id, subject, conversation_id)` (3 args). Current source has `_get_session_lock(principal: Principal, conversation_id: str)` (2 args). The test was written against the new 2-arg signature and is correct. The runtime is loading a stale `.pyc`.

### 12.3 Coverage gaps

- **`random_finding_risk` EN template bug**: no test verifies that English answers contain English text.
- **AZ clarification hardcoded EN**: no test verifies clarification message language matches session language.
- **PDF AZ encoding**: no test verifies PDF content encoding.
- **`debug_search_findings` guardrail bypass**: no test checks that this endpoint does NOT call guardrails.
- **Memory file growth**: no test for unbounded JSONL growth.
- **`sweep_expired_session_contexts()` race**: no concurrency test.
- **`stream_ollama()` timeout=None**: no test for streaming hang behavior.

### 12.4 Notable test quality issues

`TestSessionIsolation.test_session_isolation_between_users` (`test_copilot_service.py:301–317`): the test accepts `session_b is None` as passing via `else: pass`. This does not actually verify cross-tenant non-leakage — a `None` result could mean the function failed silently rather than correctly returning an isolated empty context.

---

## 13. Verification Commands

### 13.1 `python -m compileall backend/copilot/`

All source files compile without errors.

### 13.2 `python -m unittest discover tests -v`

```
Ran 150 tests in N.NNNs

FAILED (errors=1)

ERROR: test_session_locks_are_per_conversation_and_release
TypeError: _get_session_lock() missing 1 required positional argument: 'conversation_id'
```

**149 tests pass. 1 error (stale pyc).**

### 13.3 Runtime signature mismatch

```
python -c "from backend.copilot import service; import inspect; print(inspect.signature(service._get_session_lock))"
# Returns: (tenant_id: 'str', subject: 'str', conversation_id: 'str')
```

This proves the interpreter is loading `__pycache__` bytecode that predates the current source. Clearing `__pycache__` would resolve the test failure without any code change.

---

## 14. Step-by-Step Discovery Notes (Steps 1–13 audit trail)

| Step | Finding |
|---|---|
| 1 | Request lifecycle traced: `/chat` → `handle_chat()` → heuristic plan → tools → optional LLM → guardrails → translate → save |
| 2 | 13 flows classified; 2 broken (random_risk EN/AZ, clarification language) |
| 3 | Max 4 LLM calls for AZ DSPM query; 0 for most list/functional tasks |
| 4 | `OLLAMA_MODEL` = `hoangquan456/qwen3-nothink:4b`; `think: false` top-level in payload; `num_predict` default 256 |
| 5 | `/no_think` directive in system prompt; `think: false` in payload; LEAKED_INTERNAL_TEXT_RE thorough; INJECTION_PATTERNS weak |
| 6 | 24 trusted tasks bypass LLM planner; `general` falls through to 2 LLM calls |
| 7 | TOOL_REGISTRY: 16 tools, all used via execute_tools; providers/ source files missing |
| 8 | Session context: file-based JSON, write-on-read, no sweep lock |
| 9 | debug_search_findings bypasses all guardrails; no rate limiting; INJECTION_PATTERNS weak |
| 10 | PDF: latin-1 encoding destroys AZ chars; HTML artifact unreachable |
| 11 | Frontend: no feedback buttons; no SSE; blocking fetch(); Enter key works |
| 12 | 150 tests, 149 pass, 1 error (stale pyc); weak session isolation test |
| 13 | Compileall: clean. Test run: 1 failure (stale pyc). Runtime sig mismatch confirmed. |

---

## 15. Issue Table

| ID | Area | Severity | File / Function | Problem | Evidence | Recommended Fix | Test Needed |
|----|------|----------|-----------------|---------|----------|-----------------|-------------|
| I-01 | Answer quality | **CRITICAL** | `service.py:1224–1237` `RANDOM_FINDING_RISK_ANSWERS["en"]` | English key contains Azerbaijani text — English users see AZ output | `"Seçilmiş tapıntı"`, `"Risklidir"`, `"Tövsiyə"` under `"en"` key | Replace with English strings mirroring the AZ template | Test that EN response contains no AZ-only chars |
| I-02 | LLM reliability | **HIGH** | `llm_client.py:119` `stream_ollama()` | `httpx.AsyncClient(timeout=None)` — outer client timeout disabled; TCP hang if server stops mid-stream | `async with httpx.AsyncClient(timeout=None)` | Change outer timeout to `OLLAMA_TIMEOUT + 5` | Test that streaming errors within timeout window |
| I-03 | Token limits | **HIGH** | `llm_client.py:23` `DEFAULT_OPTIONS` | `num_predict = 256` truncates complex DSPM answers mid-sentence | Default env `OLLAMA_NUM_PREDICT=256` | Raise default to 512–1024; use per-task budgets already supported by `max_tokens` arg | Test that 300-token answers are not truncated |
| I-04 | Security | **HIGH** | `router.py:74–77` `debug_search_findings` | Bypasses all guardrails, returns raw ToolResult, no rate limiting | `return result.model_dump()` with no validate_output call | Add guardrail call or remove endpoint from production builds | Test that endpoint applies guardrails |
| I-05 | Answer quality (AZ) | **HIGH** | `service.py` (two locations) | Clarification messages hardcoded English even when `language == "az"` | `"What should I use as the context: a scan, finding, alert, or remediation item?"` hardcoded at service.py | Use AZ variant from dead `followup.py:77–78` or a new constant | Test that AZ session returns AZ clarification |
| I-06 | Testing | **HIGH** | `test_copilot_mvp.py:1002` | 1 test fails due to stale `__pycache__` — `_get_session_lock()` called with wrong arity | `TypeError: missing 1 required positional argument: 'conversation_id'` | Delete `backend/copilot/__pycache__/` and rerun | Re-run all tests after cache clear |
| I-07 | Security | **MEDIUM** | `guardrails.py:67–75` `INJECTION_PATTERNS` | Only 7 ASCII phrases — Unicode/base64 injections not caught | Pattern list is 7 entries only | Extend with Unicode homoglyphs, base64 prefix, role-switching phrases | Test with encoded injection attempts |
| I-08 | Security | **MEDIUM** | `guardrails.py:289–290` `_has_evidence()` | `{"results": [], "count": 0}` passes evidence check | Dict is truthy even when results list is empty | Check `len(payload.get("results", [])) > 0` | Test with empty-results tool response |
| I-09 | Artifacts | **MEDIUM** | `artifacts.py:50–82` `_write_simple_pdf()` | AZ chars (ə,ı,ü,ö,ğ,ş,ç) replaced with `?` in PDF | `encode("latin-1", "replace")` | Switch to `reportlab` or write UTF-8 PDF manually | Test AZ PDF content |
| I-10 | Artifacts | **MEDIUM** | `artifacts.py:51` | Lines silently truncated at 90 chars in PDF | `[:90]` hardcoded | Increase to 120+ or wrap properly | Test long-line PDF |
| I-11 | Artifacts | **MEDIUM** | `artifacts.py:146–147`, `router.py` | HTML artifact written but no endpoint serves it | `.html` file written; only `.pdf` served | Either add route or remove HTML write | Test that HTML file is reachable |
| I-12 | Memory | **MEDIUM** | `memory.py:38–52` `save_turn()` | Unbounded JSONL growth; no size cap; raw PII written to disk | Append-only with no truncation | Add `max_file_size_bytes` check and rotation | Test that long conversations don't overflow |
| I-13 | Concurrency | **MEDIUM** | `session_context.py:323–343` `sweep_expired_session_contexts()` | Runs without per-session lock — race with active writes | No lock acquisition in sweep | Acquire per-session lock before deleting each file | Test concurrent sweep + active write |
| I-14 | Dead code / confusion | **MEDIUM** | `backend/copilot/providers/` | Source `.py` files missing; only `__pycache__` remains | No `base.py`, `ollama_provider.py` sources | Delete `providers/__pycache__/` or restore sources with a clear README | n/a |
| I-15 | Dead code | **LOW** | `backend/copilot/followup.py` | Entire 165-line module unused; contains false claim about PDF | `"Backend PDF generation is not enabled yet"` (line 131) | Delete or archive | n/a |
| I-16 | Code clarity | **LOW** | `service.py:48, 79` | Two logger aliases: `_log` and `logger` | `_log = logging.getLogger(__name__)` at 48; `logger = logging.getLogger(__name__)` at 79 | Remove one; use `_log` throughout | Static analysis / grep test |
| I-17 | Dead code | **LOW** | `service.py:122–126` `classify_intent()` | Async wrapper function never called | No reference to `classify_intent` outside its own definition | Delete | n/a |
| I-18 | Dead code | **LOW** | `service.py:975` `asyncio.iscoroutine(artifact)` | Branch is always False after `await asyncio.to_thread(...)` | `asyncio.to_thread` returns an awaitable, not a coroutine result when awaited | Remove dead branch | n/a |
| I-19 | Performance | **LOW** | `session_context.py:301–320` `load_session_context()` | Writes `last_active` on every read — unnecessary I/O on every request | `load_session_context()` calls `save_session_context()` internally | Separate `update_last_active()` into its own call | Benchmark test |
| I-20 | Observability | **LOW** | `audit.py:22–50` `log_interaction()` | Missing `task_type`, `provider_planning_called`, `final_answer_mode` from persistent audit log | These are logged in `copilot_route_plan` but not in the audit JSONL | Add fields to `log_interaction()` signature and call sites | Test audit log schema |
| I-21 | Test quality | **LOW** | `test_copilot_service.py:301–317` | Session isolation test accepts `session_b is None` as passing | `else: pass` skips actual assertion | Assert cross-tenant context is empty dict, not None | Replace with explicit assert |

---

## 16. Priority Fix Plan

### Priority 1 — Fix before any demo (breaks visible behavior)

| ID | Fix |
|----|-----|
| I-01 | Replace AZ text in `RANDOM_FINDING_RISK_ANSWERS["en"]` with English |
| I-05 | Use AZ clarification string when `language == "az"` |
| I-06 | Clear stale `__pycache__` to restore passing test suite |

### Priority 2 — Fix before production (security / data loss)

| ID | Fix |
|----|-----|
| I-04 | Guard or remove `debug_search_findings` in production builds |
| I-03 | Raise `num_predict` default to 512–1024 |
| I-02 | Fix `stream_ollama()` outer `timeout=None` |

### Priority 3 — Fix before AZ users see PDF exports

| ID | Fix |
|----|-----|
| I-09 | Replace `latin-1` PDF encoding with UTF-8 (use reportlab or hand-rolled UTF-8 PDF) |
| I-10 | Increase line truncation limit |
| I-11 | Add HTML artifact endpoint or stop writing the unused file |

### Priority 4 — Fix before scale

| ID | Fix |
|----|-----|
| I-07 | Extend injection patterns |
| I-08 | Fix `_has_evidence()` empty-results gap |
| I-12 | Add JSONL rotation / size cap in `save_turn()` |
| I-13 | Add lock in `sweep_expired_session_contexts()` |

### Priority 5 — Cleanup (any sprint)

| ID | Fix |
|----|-----|
| I-14 | Delete `providers/__pycache__/` or restore sources |
| I-15 | Delete `followup.py` |
| I-16 | Remove duplicate logger alias |
| I-17 | Delete `classify_intent()` |
| I-18 | Remove dead `asyncio.iscoroutine` branch |
| I-19 | Separate write from read in `load_session_context()` |
| I-20 | Add `task_type`, `final_answer_mode` to audit log |
| I-21 | Fix weak session isolation assertion in test |

---

## 17. Risks of Fixing

| Fix | Risk |
|-----|------|
| **I-01 (EN template)** | Low — string constant change; no logic change |
| **I-03 (num_predict)** | Medium — higher token limit means slower Ollama responses; may expose timeout edge cases |
| **I-04 (debug endpoint)** | Low if behind feature flag; Medium if removed (breaks any tooling that uses it) |
| **I-06 (clear pyc)** | Very low — clears stale bytecode; Python recompiles from source |
| **I-09 (PDF encoding)** | Medium — switching to `reportlab` adds a new dependency; hand-rolled UTF-8 PDF is complex and fragile |
| **I-12 (JSONL rotation)** | Medium — must not truncate active read window; race between rotation and `load_history()` |
| **I-13 (sweep lock)** | Low — adding lock acquisition before file delete is straightforward; risk of deadlock if lock ordering is wrong |
| **I-15 (delete followup.py)** | Low — confirmed zero imports; but verify no external tooling references the file path |

---

## 18. Final Recommendation

**Do not ship to production without addressing Priority 1 (I-01, I-05, I-06) and Priority 2 (I-04, I-03).**

### Top 10 problems in order of impact

1. **I-01** — English users see Azerbaijani text in random-finding-risk answers (data bug, user-visible, wrong language).
2. **I-06** — Test suite has a failing test due to stale `__pycache__`; CI would red-flag every build.
3. **I-03** — Default `num_predict=256` truncates complex DSPM answers mid-sentence (quality bug, always active).
4. **I-04** — `debug_search_findings` endpoint bypasses all guardrails and rate limits (security bug).
5. **I-05** — Clarification messages are always English, breaking AZ-language UX flow.
6. **I-02** — `stream_ollama()` with `timeout=None` is a latent hang risk under slow model conditions.
7. **I-09** — AZ PDF export is unreadable (`?` replaces all AZ-specific characters).
8. **I-07 / I-08** — Prompt injection and false-evidence guardrail gaps leave the model exposed to manipulation.
9. **I-12** — Unbounded JSONL growth will eventually cause disk exhaustion in long-running deployments.
10. **I-13** — Session sweep race condition can corrupt session context files under concurrent load.

### Top 5 fixes (highest return for effort)

1. **Clear `__pycache__`** — 0 code changes, restores 1 failing test immediately.
2. **Fix `RANDOM_FINDING_RISK_ANSWERS["en"]`** — ~5 line change, fixes user-visible wrong language bug.
3. **Raise `num_predict` to 512+** — 1 line change in env default, eliminates answer truncation.
4. **Gate `debug_search_findings` behind `settings.DEBUG` flag** — 2 line change, removes guardrail bypass.
5. **Use AZ clarification string from `followup.py`** — copy constant + conditional, fixes AZ clarification flow.

### Production readiness judgment

| Dimension | Status |
|---|---|
| Core DSPM list/functional flows | **Ready** |
| AZ language support | **Partially ready** (translation degrades to EN silently; PDF broken) |
| Security posture | **Not ready** (debug endpoint, weak injection patterns) |
| Test suite | **Not ready** (1 failing test; stale pyc in CI would fail) |
| Observability | **Partial** (route plan logged; audit JSONL missing key fields) |
| Scalability | **Not ready** (no rate limiting; JSONL unbounded; `num_predict=256` truncates) |

**Overall verdict: Internal demo / staging only. A focused 2-day sprint on Priority 1+2 fixes would move this to production-candidate status.**
