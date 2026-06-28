# DSPM Copilot — Internal System Analysis

**Purpose:** Pre-implementation analysis for skill/workflow upgrade.  
**Branch:** `copilot-understanding-rebuild`  
**Date:** 2026-06-27

---

## 1. Current Request Lifecycle

```
User message
  → POST /api/v1/copilot/chat (router.py)
  → handle_chat(message, principal, conversation_id, scan_id) (service.py:906)
      ├── validate_input(message, principal)                    — guardrails check
      ├── memory.load_history(tenant_id, conv_id)              — conversation history
      ├── analyze_message(message)                             — language/intent detection (prompts.py)
      ├── load_session_context(principal, conv_id)             — file-based JSON
      ├── _resolve_answer_language(...)                        — EN/AZ detection
      ├── get_canned_response(message, target_language)        — small_talk/capability_help → RETURN (0 LLM)
      ├── plan_request(message, session_state)                 — planner.py
      │     ├── heuristic_plan()                               — 24+ task types, regex-based
      │     └── call_ollama() [only if task not in _HEURISTIC_TRUSTED_TASKS]
      ├── Early exits:
      │     ├── artifact_lookup                                — RETURN (0 LLM)
      │     ├── artifact_export / report_generation            — RETURN (0 LLM)
      │     ├── language_switch                                — generate_general_answer → RETURN (1 LLM)
      │     ├── clarification                                  — RETURN (0 LLM)
      │     └── !requires_evidence                             — generate_general_answer → RETURN (1 LLM)
      ├── FUNCTIONAL_TASKS path:                               — RETURN (0 LLM)
      │     scan_comparison, finding_history, compliance_mapping,
      │     severity_distribution, remediation_status
      │     → _functional_tool_result() → _render_functional_answer() → deterministic
      ├── SELECTED_ITEM_TASKS path:                            — RETURN (0-1 LLM)
      │     critical_finding_details, critical_finding_risk_explanation,
      │     critical_finding_remediation
      │     → _selected_item_tool_result() → generate_selected_item_answer() or deterministic(AZ)
      └── Default path:                                        — RETURN (1 LLM)
            → _intent_for_plan() → execute_tools() → generate_answer()
            Exception: LIST_TASKS with get_findings_by_severity → _render_critical_findings() (0 LLM)
```

## 2. Current Backend DSPM Tools (16 total)

| # | Tool | Function | Data Source | Returns |
|---|------|----------|-------------|---------|
| 1 | `get_executive_dashboard` | Executive summary | `read_scan_report` | Dashboard stats |
| 2 | `get_scan_history` | Scan history list | `read_scan_history` | Scan list |
| 3 | `get_scan_report` | Full scan report | `read_scan_report` | Report JSON |
| 4 | `search_findings` | Search findings by query | `read_scan_report` | Matching findings |
| 5 | `get_findings_by_severity` | Filter by severity | `read_scan_report` | Severity-filtered list |
| 6 | `get_high_risk_assets` | High-risk files | `read_scan_report` | Top risky assets |
| 7 | `explain_risk_for_asset` | Risk explanation for asset | `read_scan_report` | Risk detail |
| 8 | `get_recent_alerts` | Recent alerts | `read_alerts` | Alert list |
| 9 | `search_audit_events` | Audit log search | `read_audit_log` | Audit events |
| 10 | `generate_remediation_summary` | Remediation advice | `read_scan_report` | Recommendations |
| 11 | `get_finding_detail` | Single finding detail | `read_scan_report` | Finding JSON |
| 12 | `compare_scans` | Scan comparison | `skills.compare_recent_scans` | Diff summary |
| 13 | `get_finding_history` | Finding across scans | `skills.finding_history` | History timeline |
| 14 | `get_remediation_status` | Remediation check | `skills.remediation_status` | Status + evidence |
| 15 | `get_severity_distribution` | Severity breakdown | `skills.severity_distribution` | Counts + top types |
| 16 | `get_compliance_mapping` | Compliance frameworks | `skills.compliance_mapping` | Framework mapping |

## 3. Current Tool Registry Status

### TOOL_REGISTRY (service.py:58-75)
Maps 16 string names to tool functions. Used only for introspection; actual dispatch is in `execute_tools()` via if/elif chain.

### INTENT_TOOL_MAP (prompts.py:18-26)
Maps 7 intents to tool lists:
- `executive_summary` → `[get_scan_report, get_executive_dashboard]`
- `finding_search` → `[search_findings, get_findings_by_severity]`
- `asset_risk` → `[get_high_risk_assets, explain_risk_for_asset]`
- `remediation_advice` → `[generate_remediation_summary, get_scan_report]`
- `audit_query` → `[search_audit_events]`
- `alert_summary` → `[get_recent_alerts, get_findings_by_severity]`
- `general` → `[get_scan_report, get_executive_dashboard]`

### SKILL_REGISTRY (skills/__init__.py:15-21)
Maps 5 skill names to deterministic functions:
- `compliance_mapping`, `severity_distribution`, `scan_comparison`, `finding_history`, `remediation_status`

## 4. Current Deterministic Renderers

| Renderer | Task Type | LLM Calls | Location |
|----------|-----------|-----------|----------|
| `_render_critical_findings` | LIST_TASKS + get_findings_by_severity | 0 | service.py:430 |
| `_render_scan_comparison` | scan_comparison | 0 | service.py:636 |
| `_render_finding_history` | finding_history | 0 | service.py:664 |
| `_render_remediation_status` | remediation_status | 0 | service.py:679 |
| `_render_severity_distribution` | severity_distribution | 0 | service.py:689 |
| `_render_compliance_mapping` | compliance_mapping | 0 | service.py:708 |
| `_render_functional_answer` | All FUNCTIONAL_TASKS | 0 | service.py (dispatcher) |
| `_deterministic_item_answer` | SELECTED_ITEM_TASKS (AZ) | 0 | service.py |
| `_clarification_answer` | clarification | 0 | service.py:109 |
| `_artifact_answer` | artifact_export | 0 | service.py:268 |

## 5. Requests That Already Bypass LLM (0 LLM calls)

Via `_HEURISTIC_TRUSTED_TASKS` (24 entries) + FUNCTIONAL_TASKS dispatch:
- Critical findings list → deterministic renderer
- Scan comparison → deterministic renderer
- Finding history → deterministic renderer
- Remediation status → deterministic renderer
- Severity distribution → deterministic renderer
- Compliance mapping → deterministic renderer
- Follow-up correction → re-renders with new limit
- Complaint repair → re-renders corrected list
- Artifact export / report generation → PDF/HTML generation
- Small talk / capability_help → canned responses
- Clarification → static string
- Language switch (partially — still uses LLM for general answer)

## 6. Requests That Still Call LLM Unnecessarily

| Request Type | Current Path | LLM Calls | Could Be |
|---|---|---|---|
| "How many critical findings?" | execute_tools → generate_answer | 1 | 0 (count from data) |
| "Show me the dashboard" | execute_tools → generate_answer | 1 | 0 (deterministic render) |
| "What was the latest scan?" | execute_tools → generate_answer | 1 | 0 (deterministic render) |
| Selected item detail (EN) | generate_selected_item_answer | 1 | 0 (deterministic render) |
| Selected item risk explanation | generate_selected_item_answer | 1 | 0 (with template) |
| Random finding risk | execute_tools → generate_answer | 1 | 0 (template fill) |
| General DSPM question | execute_tools → generate_answer | 1 | Keep (needs explanation) |

## 7. Current Planner Limitations

1. **Single task_type:** `RoutePlan` has one `task_type` field — cannot represent compound requests
2. **No multi-intent:** "Show critical findings and explain the first one" routes to one task
3. **No step dependencies:** No concept of "step 2 needs output of step 1"
4. **No workflow state:** Each request is independent; no concept of a multi-step plan
5. **Fixed INTENT_TOOL_MAP:** Each intent maps to a fixed set of tools, no dynamic composition

## 8. Skill Registry Design Requirements

The new skill registry must:
1. **Layer above** existing TOOL_REGISTRY (not replace it)
2. **Classify each skill** as deterministic vs requires_llm
3. **Map user intent** → one or more skills
4. **Support compound workflows:** skill A output feeds skill B
5. **Preserve existing routing:** all current heuristic_plan paths must continue working
6. **Not increase hardware pressure:** no new embeddings, vector DB, or heavy processes

## 9. Multi-Intent Decomposition Needs

Example compound requests and their decomposition:
- "Show critical findings and explain the first one" → [critical_findings_list, critical_finding_details(index=1)]
- "Compare scans and show new critical ones" → [scan_comparison, filter(new_critical)]
- "Generate a report with severity breakdown" → [severity_distribution, report_generation]
- "Show critical findings and generate a PDF" → [critical_findings_list, report_generation]

## 10. Architecture Constraints

- **No new external dependencies** (no vector DB, no MCP, no multi-agent)
- **OLLAMA_MAX_CONCURRENT = 2** — compound workflows must not increase concurrent LLM calls
- **Deterministic first:** always try deterministic path before LLM
- **Backward compatible:** all existing test assertions must hold
- **Bilingual:** all new renderers must support EN + AZ
