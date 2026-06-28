# DSPM AI Copilot Technical Implementation Report

## 1. Executive Summary

The DSPM AI Copilot is now a local-first assistant for the dashboard. It accepts a chat message, authenticates the current backend principal, detects language and intent, plans the task, retrieves bounded DSPM evidence from the existing backend store, validates the route, generates or renders an answer, stores session context, writes an audit event, and returns structured metadata to the frontend.

Current implemented capabilities include:

| Capability | Status | Notes |
| --- | --- | --- |
| List latest critical findings / critical alerts | Implemented | Critical alerts are usually backed by per-file critical findings in the latest scan. The list renderer is deterministic. |
| Show details for a specific finding filename | Implemented | Filename targets such as `release_secret_data_008.yaml` resolve through `get_finding_detail`. |
| Show wide details for the last shown finding | Implemented | Follow-up references such as `last critical alert` resolve through session context. |
| Recommend remediation | Implemented for selected findings | Uses selected finding evidence and risk/remediation fields. |
| Explain why an indexed finding is risky | Implemented | References such as `number 2` resolve against `last_shown_items`. |
| Remember conversation context | Implemented | Conversation-scoped and tenant/user-isolated context is stored under backend data storage. |
| Use real latest scan data | Implemented | Tools read the same stored scan reports used by the backend/dashboard. |
| Avoid repeating a list when details are requested | Implemented | Selected-item task routing bypasses the list renderer. |
| Azerbaijani handling | Implemented with limits | The Copilot generates canonical English first, then translates/finalizes Azerbaijani with quality gates. |
| PDF/export artifact creation | Partial / limited | The Copilot can classify export/report requests but does not yet create new PDF artifacts in the chat flow. |

## 2. Original Problems

The original Copilot behavior failed on common DSPM workflows:

```text
give me 5 critical alerts
```

This could return wrong or incomplete data because alert wording was not consistently mapped to the real per-file critical findings stored in scan reports.

```text
give me information about release_secret_data_008.yaml critical alert
```

This often repeated the critical-alert list instead of treating the filename as a selected finding and returning details.

```text
no give me wide information about last critical alert
```

This also tended to repeat the list instead of resolving the previous last shown item.

Additional multilingual failures existed:

```text
nətərsən
necəsən
Son scanda tapılan critical alertlərin sayın ver
Give me top 5 critical alert
```

The system mixed English, Azerbaijani, and broken Turkish-like phrasing. English questions sometimes received Azerbaijani boilerplate such as `Tövsiyə`, while Azerbaijani questions sometimes received English or malformed local-model output.

## 3. Root Cause Analysis

The main root causes were architectural, not just wording issues:

1. The intent classifier was too shallow. It detected broad categories but did not preserve task-level distinctions such as list versus details versus remediation.
2. Messages containing `critical alert` were routed to list workflow too aggressively, even when the user asked for `information`, `wide information`, a filename, or a numbered item.
3. Planner output was sometimes ignored or weakened by later execution logic.
4. Execution checked broad `intent` rather than the more specific `task_type`.
5. Session context did not reliably store and use `last_shown_items`.
6. Entity resolution did not consistently resolve filenames, the last item, or item indexes.
7. Details, remediation, and risk workflows could fall back to the list workflow because they shared the same critical-alert keywords.
8. The local model (now `hoangquan456/qwen3-nothink:4b`) is weak at direct Azerbaijani generation, so asking it to answer directly in Azerbaijani caused mixed and broken output.

The fix was to keep the local model, but put deterministic routing, task validation, entity resolution, evidence retrieval, and output quality gates around it.

## 4. High-Level Architecture

```text
User Message
   |
   v
Router / API Endpoint
   |
   v
Copilot Service
   |
   v
Language Analysis
   |
   v
Provider/LLM Planning
   |
   v
Deterministic Plan Fixup
   |
   v
Session Context Resolver
   |
   v
Task-Type Router
   |
   +--> Critical Findings List Workflow
   +--> Finding Details Workflow
   +--> Remediation Workflow
   +--> Risk Explanation Workflow
   +--> Scan Summary / Report Workflow
   |
   v
Evidence Retrieval Tools
   |
   v
Response Builder
   |
   v
Guardrails / Quality Gate
   |
   v
Frontend Chat UI
```

Key design rule: the model may help plan and explain, but it must not invent scan IDs, counts, filenames, findings, risks, or evidence. DSPM facts come from backend tools.

## 5. Full Request Lifecycle

### Example: `give me last 5 critical alerts`

| Step | Value |
| --- | --- |
| Detected language | `en` |
| Planner output | `task_type=critical_findings_list`, `intent=critical_findings`, `source=latest_scan`, `requested_limit=5` |
| Session lookup | Existing context is optional; latest scan is the source of truth. |
| Tools used | `get_findings_by_severity(severity="CRITICAL", limit=5)` |
| Response mode | Deterministic list renderer |
| Final response style | Shows scan ID, total critical findings/files, shown count, and numbered filenames. |

### Example: `give me information about release_secret_data_008.yaml critical alert`

| Step | Value |
| --- | --- |
| Detected language | `en` |
| Planner output | `task_type=critical_finding_details`, `target_entity=release_secret_data_008.yaml`, `target_reference=explicit_filename` |
| Session lookup | Checks prior shown items first if available; explicit filename can also resolve from latest scan. |
| Tools used | `get_finding_detail(identifier="release_secret_data_008.yaml")` |
| Response mode | Selected-item answer, usually LLM explanation with deterministic fallback |
| Final response style | Details for the selected finding only, not the list again. |

### Example: `why is number 2 risky`

| Step | Value |
| --- | --- |
| Detected language | Usually `en`, unless session preference is Azerbaijani |
| Planner output | `task_type=critical_finding_risk_explanation`, `target_reference=shown_item_index`, `target_index=2` |
| Session lookup | Reads `last_shown_items[1]` from the same conversation/user/tenant. |
| Tools used | `get_finding_detail(identifier=<item 2 filename>)` |
| Response mode | Evidence-based risk explanation |
| Final response style | Explains detected sensitive types, why they matter, impact, and next steps. |

## 6. Question Understanding and Planning

Planning is implemented in `backend/copilot/planner.py`. The main entry point is `plan_request(message, session_context)`.

The planner has two layers:

1. A deterministic heuristic planner: `heuristic_plan`.
2. A local Ollama JSON planner: `call_ollama(..., json_mode=True)`, bounded by `COPILOT_PLANNER_TIMEOUT`.

The heuristic plan is always computed first. If Ollama returns valid JSON, `_coerce_plan` accepts only safe values and preserves deterministic DSPM decisions for critical workflows.

Sample route plans:

```json
{
  "message": "give me last 5 critical alerts",
  "task_type": "critical_findings_list",
  "intent": "critical_findings",
  "source": "latest_scan",
  "requested_limit": 5,
  "target_reference": null,
  "requires_evidence": true
}
```

```json
{
  "message": "give me information about release_secret_data_008.yaml critical alert",
  "task_type": "critical_finding_details",
  "intent": "critical_finding_details",
  "source": "latest_scan_or_session",
  "target_entity": "release_secret_data_008.yaml",
  "target_reference": "explicit_filename",
  "requires_evidence": true
}
```

```json
{
  "message": "no give me wide information about last critical alert",
  "task_type": "critical_finding_details",
  "intent": "critical_finding_details",
  "source": "current_session",
  "target_reference": "last_shown_critical_finding",
  "target_index": -1,
  "detail_level": "wide",
  "requires_evidence": true
}
```

```json
{
  "message": "what u recommend for last critical alert",
  "task_type": "critical_finding_remediation",
  "intent": "critical_finding_remediation",
  "source": "current_session",
  "target_reference": "last_shown_critical_finding",
  "requires_evidence": true
}
```

```json
{
  "message": "why is number 2 risky",
  "task_type": "critical_finding_risk_explanation",
  "intent": "critical_finding_explanation",
  "source": "current_session",
  "target_reference": "shown_item_index",
  "target_index": 2,
  "requires_evidence": true
}
```

If the provider plan is weak, invalid, times out, or incorrectly classifies a deterministic DSPM task, the heuristic/fixup layer wins.

## 7. Deterministic Plan Validation

Deterministic validation is needed because local LLM planning can be inconsistent, especially when one message contains both `critical alert` and `information`.

The effective priority order is:

1. report/export
2. remediation/recommendation
3. details/information/wide information
4. risk explanation
5. correction/complaint repair
6. list request
7. clarification/small talk

Example problem:

```text
give me information about release_secret_data_008.yaml critical alert
```

A weak classifier may see `critical alert` and choose a list. The fixup sees `information` and an explicit filename, then forces:

```json
{
  "task_type": "critical_finding_details",
  "target_entity": "release_secret_data_008.yaml",
  "target_reference": "explicit_filename"
}
```

This prevents the list workflow from hijacking details, remediation, and risk-explanation tasks.

## 8. Task Execution Routing

Routing only by broad `intent` was wrong because the same intent phrase can imply different actions:

| Message | Broad phrase | Correct task |
| --- | --- | --- |
| `give me last 5 critical alerts` | critical alert | `critical_findings_list` |
| `give me information about ... critical alert` | critical alert | `critical_finding_details` |
| `what u recommend for last critical alert` | critical alert | `critical_finding_remediation` |
| `why is number 2 risky` | risky | `critical_finding_risk_explanation` |

The correct routing concept is:

```python
task_type = plan.task_type

if task_type == "critical_findings_list":
    ...
elif task_type == "critical_finding_details":
    ...
elif task_type == "critical_finding_remediation":
    ...
elif task_type == "critical_finding_risk_explanation":
    ...
```

Actual implementation:

- `backend/copilot/planner.py`: `RoutePlan`, `heuristic_plan`, `_coerce_plan`, `plan_request`.
- `backend/copilot/service.py`: task sets `LIST_TASKS`, `DETAIL_TASKS`, `REMEDIATION_TASKS`, `RISK_EXPLANATION_TASKS`, `SELECTED_ITEM_TASKS`, and the routing inside `handle_chat`.

## 9. Session Context and Follow-Up Memory

After a meaningful DSPM answer, `backend/copilot/session_context.py` builds a structured context object and stores it by tenant, user, and conversation.

Sample session state:

```json
{
  "last_result_type": "critical_findings_list",
  "last_scan_id": "20260623222900908328",
  "last_total_count": 72,
  "last_requested_limit": 5,
  "last_shown_items": [
    {
      "index": 1,
      "name": "release_secret_data_008.yaml",
      "severity": "CRITICAL",
      "risk_score": 95,
      "risk_types": ["private_key", "jwt"]
    }
  ],
  "last_item": {
    "index": 5,
    "name": "release_secret_devops_008.yaml"
  }
}
```

The real context also stores:

- `conversation_id`
- `tenant_id`
- `user_id`
- `last_intent`
- `last_language`
- `user_language`
- `answer_language`
- `language_preference`
- `last_entities`
- `last_tool_names`
- `last_tool_result_summary`
- `last_answer_summary`
- `last_recommended_actions`
- `updated_at`

What is not stored:

- raw full documents
- raw secret values
- local absolute paths
- raw full prompts
- cross-tenant context

Conversation isolation is enforced by the path and loader:

```text
data/copilot/<tenant>/session_context/<user>_<conversation>.json
```

`load_session_context` returns `None` if the stored tenant or user does not match the authenticated principal.

## 10. Entity Resolution

Entity resolution is implemented in two places:

- `backend/copilot/planner.py`: `_target_entity`, `_target_index`, `_reference_from_text`.
- `backend/copilot/service.py`: `_resolve_plan_item`, `_selected_item_tool_result`.

Resolution examples:

| User reference | Resolution |
| --- | --- |
| `release_secret_data_008.yaml` | explicit filename from message |
| `last critical alert` | `last_item` from previous shown critical findings |
| `last one` | `target_index=-1`, then previous `last_item` |
| `that one` | `current_item`, then `last_item`, then last shown item |
| `number 2` | item with `index=2` from `last_shown_items` |
| `2nd one` | item with `index=2` from `last_shown_items` |
| `why is number 2 risky` | item 2 plus risk explanation task |

Resolution order:

1. explicit filename
2. last shown item
3. shown item index
4. current selected finding
5. clarification if unresolved

## 11. DSPM Evidence Retrieval

DSPM data comes from the existing backend store, not from the LLM.

Relevant storage:

- Database path: `backend.store.DB_PATH`, defaulting to `data/dspm.sqlite`, or `DSPM_DB_PATH` if set.
- Main table: `scan_reports`.
- Alert summary table: `alert_events`.
- Main read functions: `read_scan_report`, `read_scan_history`, `read_alerts`, `read_audit_log`.

Tool layer:

- `get_scan_report`
- `get_scan_history`
- `get_findings_by_severity`
- `get_finding_detail`
- `get_recent_alerts`
- `get_high_risk_assets`
- `generate_remediation_summary`
- `search_audit_events`

Latest scan selection is delegated to `read_scan_report(tenant_id)` when no scan ID is provided. This aligns Copilot answers with the dashboard source of truth.

Critical findings are extracted from the latest report's `files` array by risk level. Alert summary rows may exist in `alert_events`, but the actionable per-file evidence is usually stored as findings/files. For this reason, the Copilot explicitly explains that critical alerts are represented as critical findings/files when no separate alert objects provide enough detail.

## 12. Critical Findings / Critical Alerts Workflow

Workflow for:

```text
give me last 5 critical alerts
give me last 10 critical alerts
```

Steps:

1. `language.py` and `language_detector.py` detect language.
2. `planner.py` returns `task_type=critical_findings_list`.
3. `service.py` routes to list workflow.
4. `execute_tools` calls `get_findings_by_severity`.
5. `tools.py` reads the latest scan report and filters `files` where risk level is `CRITICAL`.
6. The result is sorted by risk score and limited to the requested count.
7. `_render_critical_findings` renders a deterministic numbered list.
8. `session_context.build_context` stores `last_shown_items`, `last_item`, `last_total_count`, and scan ID.

The LLM is not allowed to count or invent list items. The deterministic renderer uses the structured tool payload only.

## 13. Details Workflow

Workflow for:

```text
give me information about release_secret_data_008.yaml critical alert
```

Steps:

1. Planner returns `task_type=critical_finding_details`.
2. Filename extraction sets `target_entity=release_secret_data_008.yaml`.
3. Resolver chooses the explicit filename.
4. `get_finding_detail` looks up the file in the latest or selected scan.
5. `generate_selected_item_answer` builds item-specific evidence.
6. Ollama may produce the final explanation in canonical English.
7. If Ollama fails, times out, returns bad text, or repeats the full list, `_deterministic_item_answer` is used.
8. Output is cleaned, validated, translated if needed, and saved.

Expected output shape:

```text
File / selected finding name
Severity
Risk score
Detected sensitive types
Evidence-backed explanation
Unavailable fields are not inferred
```

The stale-list guard is `_looks_like_full_critical_list`.

## 14. Remediation Workflow

Workflow for:

```text
what u recommend for last critical alert
```

Steps:

1. Planner returns `task_type=critical_finding_remediation`.
2. `last critical alert` resolves to the previous `last_item`.
3. `get_finding_detail` retrieves the selected finding.
4. The answer uses risk/remediation fields from the item evidence.
5. The model may explain remediation in natural language.
6. Deterministic fallback recommends restricting access, rotating confirmed exposed keys/tokens, and re-scanning.

The workflow must not invent owners, tickets, SLA dates, or confirmed exploitation. It can only explain actions supported by the finding's risk types and remediation fields.

## 15. Risk Explanation Workflow

Workflow for:

```text
why is number 2 risky
```

Steps:

1. Planner detects `target_index=2` and `task_type=critical_finding_risk_explanation`.
2. `_resolve_plan_item` finds item 2 in `last_shown_items`.
3. `get_finding_detail` retrieves the full finding.
4. The answer explains detected sensitive types and likely impact.
5. Guardrails prevent local paths, debug footers, malformed language, and stale list output.

For Azerbaijani answers, this selected-item workflow uses deterministic canonical English and final-step Azerbaijani translation to avoid broken local-model Azerbaijani.

## 16. Scan Summary / Report / Artifact Workflow

Current support:

| Request | Status | Behavior |
| --- | --- | --- |
| `give me last scan report` | Partial | Can route to scan/report evidence through existing tools, but rich report composition is not fully implemented in chat. |
| `export this as PDF` | Partial / safely blocked | The planner can classify `artifact_export`, but the Copilot should not fake a generated PDF. |
| `where is pdf` | Partial | Can clarify or explain no artifact exists if no artifact was generated. |

The schema includes an optional `artifact` field, but the current Copilot flow does not create a real PDF artifact in the chat response. This remains a TODO.

## 17. Provider / Ollama / OpenRouter Architecture

Default provider:

- `backend/copilot/llm_client.py`
- `OLLAMA_HOST`, default `http://localhost:11434`
- `OLLAMA_MODEL`, default `hoangquan456/qwen3-nothink:4b`
- `OLLAMA_TIMEOUT`, default `60`
- `OLLAMA_MAX_CONCURRENT`, default `2`

Ollama is used for:

- JSON planning, with `json_mode=True`
- final selected-item or general explanations
- optional Azerbaijani translation attempts when deterministic translation does not cover a pattern

The current source tree does not contain active provider source files under `backend/copilot/providers/`; only bytecode cache files were observed there. Therefore, no active OpenRouter provider is verified in the current source. OpenRouter is not used by default and should not be considered active unless actual source code and environment configuration are added and reviewed.

Safety rules:

- Remote fallback is not active.
- Local Ollama remains the default.
- Prompts and answers are cleaned before returning to the UI.
- Sensitive values should not be sent to any remote provider unless a future implementation explicitly adds redaction and user-approved configuration.

## 18. Multilingual and Azerbaijani Handling

Multilingual handling is implemented in these files:

- `backend/copilot/language_detector.py`
- `backend/copilot/language.py`
- `backend/copilot/translator.py`
- `backend/copilot/az_vocabulary.py`
- `backend/copilot/guardrails.py`
- `backend/copilot/service.py`

Flow:

1. Detect the current user message language only.
2. Resolve answer language from explicit switch, current Azerbaijani input, or session language preference.
3. Build canonical internal prompts in English.
4. Generate final factual answer in English.
5. If target language is Azerbaijani, translate at the final visible-answer step.
6. Preserve filenames, scan IDs, severity labels, and technical terms.
7. Run Azerbaijani quality gate.
8. If translation quality fails, retry once with a stricter local translation prompt or fall back to safe English with a note.

Known model issue:

The local model (`hoangquan456/qwen3-nothink:4b`) is weak for direct Azerbaijani generation. The implementation avoids relying on direct Azerbaijani generation for critical Copilot workflows.

Examples verified in the UI:

```text
azərbaycan dilində danışa bilirsən?
```

returns a clean Azerbaijani capability answer.

```text
mənə son 5 kritik tapıntını göstər
```

returns an Azerbaijani critical-finding list while preserving filenames and terms such as `CRITICAL`, `private_key`, and `jwt`.

## 19. Guardrails and Quality Gates

Guardrails are implemented mainly in `backend/copilot/guardrails.py` and `backend/copilot/az_vocabulary.py`.

They cover:

| Guardrail | Status | Implementation |
| --- | --- | --- |
| No raw secrets in session context | Implemented | `session_context.sanitize_text` redacts credential-like fragments. |
| No absolute local paths in visible answers | Implemented | `clean_answer_text` strips Windows and Unix local paths to basenames. |
| No fake PDF claims | Partial | The flow does not create artifacts; report/export remains limited. |
| No stale list response for details/remediation/risk | Implemented | `_looks_like_full_critical_list` rejects list-looking selected-item answers. |
| No hallucinated findings | Implemented by design | Tools retrieve facts; fallback is used when evidence is missing. |
| No broken Azerbaijani | Implemented with limits | `az_translation_quality_failed` blocks known bad fragments and mixed-language output. |
| No wrong-language boilerplate | Implemented | `clean_language_boilerplate` and `has_wrong_language_boilerplate`. |
| Prompt injection patterns | Basic | `validate_input` blocks common injection phrases. |

## 20. Frontend Integration

Frontend files:

- `frontend/index.html`
- `frontend/app.js`
- `frontend/styles.css`

API endpoint:

```text
POST /api/v1/copilot/chat
```

Frontend behavior:

1. The floating Copilot widget is rendered in `frontend/index.html`.
2. `frontend/app.js` reads the textarea message.
3. It sends `{ "message": "...", "conversation_id": "..." }` to `/api/v1/copilot/chat`.
4. The conversation ID is preserved in session storage under `dspm-copilot-conversation-id`.
5. The assistant answer is inserted into the chat UI.
6. Error responses render as Copilot errors.

Known frontend limitations:

- The current visible widget focuses on answer text and metadata status.
- Artifact link rendering exists in the API schema conceptually, but artifact creation is not complete in the backend chat flow.

## 21. Tests and Verification

Primary test file:

```text
tests/test_copilot_mvp.py
```

Coverage table:

| Area | Coverage |
| --- | --- |
| Auth and health endpoint | Copilot health requires auth and checks Ollama/storage status. |
| Same SQLite storage as backend | Copilot reads backend scan data by tenant. |
| No-data fallback | Returns safe fallback when no evidence exists. |
| Critical list workflow | Latest critical findings, limit parsing, deterministic list rendering. |
| Provider planning | Planner can use Ollama JSON mode; deterministic fixup overrides weak plans. |
| Session context | Stores `last_shown_items`, `last_item`, scan ID, language preference. |
| Entity resolver | Filename, last item, wide details, recommendation, number 2 risk. |
| Language/intent | Azerbaijani and English small talk/help/DSPM examples. |
| Translation | Deterministic Azerbaijani translation and quality gate. |
| Guardrails | Local path cleanup, wrong-language boilerplate, malformed output. |
| Frontend widget | DOM elements, JS wiring, CSS existence. |

Commands run during implementation:

```powershell
python -m compileall backend\copilot tests
python -m unittest tests.test_copilot_mvp
```

Result observed after the latest language fixes:

```text
Ran 45 tests in ~8.6s
OK
```

Warnings observed:

- `ResourceWarning: unclosed database`
- Starlette/httpx deprecation warning

These warnings did not fail the suite, but they should be cleaned separately.

## 22. Real UI Retest Results

English/DSPM UI sequence:

| Turn | Expected behavior | Actual behavior | Result |
| --- | --- | --- | --- |
| `give me last 5 critical alerts` | Show latest 5 critical findings/files from real scan data. | Verified in prior UI/API testing as deterministic critical list. | Pass |
| `give me information about release_secret_data_008.yaml critical alert` | Show details for that filename, not the list. | Verified by selected finding details workflow and tests. | Pass |
| `no give me wide information about last critical alert` | Resolve previous last item and show wide details. | Verified in tests and workflow. | Pass |
| `what u recommend for last critical alert` | Resolve previous last item and recommend remediation. | Verified in tests and workflow. | Pass |
| `why is number 2 risky` | Resolve item 2 and explain risk. | Verified in tests and final UI pass after Azerbaijani switch. | Pass |
| `give me last 10 critical alerts` | Re-list latest 10 critical findings and update session context. | Verified in tests. | Pass |

Multilingual UI sequence:

| Turn | Expected behavior | Actual behavior | Result |
| --- | --- | --- | --- |
| `azərbaycan dilində danışa bilirsən?` | Clean Azerbaijani capability answer. | Returned clean Azerbaijani capability answer. | Pass |
| `mənə son 5 kritik tapıntını göstər` | Azerbaijani critical findings list using real scan data. | Returned 72 total critical findings/files, showing 5. | Pass |
| `release_secret_data_008.yaml haqqında geniş məlumat ver` | Azerbaijani selected-finding details. | Returned selected finding, severity, risk score, sensitive types. | Pass |
| `gəl ingilis dilində danışaq` | Switch to English without using previous DSPM context. | Returned `I will answer in English.` | Pass |
| `give me details about the last critical alert` | English details for last item. | Returned English details for selected critical finding. | Pass |
| `azərbaycanca cavab ver` | Switch back to Azerbaijani. | Returned `Azərbaycanca cavab verəcəyəm.` | Pass |
| `why is number 2 risky` | Azerbaijani risk explanation for item 2. | Returned Azerbaijani risk explanation, preserving technical terms. | Pass |

## 23. File-by-File Explanation

### `backend/copilot/planner.py`

- What changed: Introduced/uses `RoutePlan`, `task_type`, heuristic planning, provider JSON planning, and deterministic `_coerce_plan`.
- Why it changed: Broad intent was insufficient for list/details/remediation/risk workflows.
- Key functions/classes: `RoutePlan`, `heuristic_plan`, `plan_request`, `_target_entity`, `_target_index`, `_coerce_plan`.
- How it interacts with other files: Called by `service.handle_chat`; uses `language.analyze_message` and `llm_client.call_ollama`.
- Risks/limitations: Heuristics are intentionally conservative; new task types require updates here and in `service.py`.

### `backend/copilot/service.py`

- What changed: Central orchestration now routes by `plan.task_type`, resolves session items, executes tools, finalizes language, saves context, and audits.
- Why it changed: Details/remediation/risk tasks were being swallowed by list routing.
- Key functions/classes: `handle_chat`, `execute_tools`, `_resolve_plan_item`, `_selected_item_tool_result`, `_render_critical_findings`, `generate_selected_item_answer`, `_finalize_visible_answer`.
- How it interacts with other files: Calls planner, tools, prompts, memory, session_context, guardrails, translator, audit, and schemas.
- Risks/limitations: It is the largest orchestration file; future changes should avoid reintroducing intent-only routing.

### `backend/copilot/session_context.py`

- What changed: Stores structured current-session context including `last_shown_items`, `last_item`, language preference, scan ID, and safe summaries.
- Why it changed: Follow-ups need conversation memory without cross-session leakage.
- Key functions/classes: `build_context`, `save_session_context`, `load_session_context`, `_shown_items`, `sanitize_text`.
- How it interacts with other files: Called by `service.py`.
- Risks/limitations: File-based storage is simple and local; higher-scale deployments may need a managed session store.

### `backend/copilot/tools.py`

- What changed: Provides structured, evidence-backed tool outputs for scan reports, severity findings, details, alerts, high-risk assets, remediation, and audit.
- Why it changed: User-facing text in tools caused mixed language and stale formatting. Tools should return facts, not final prose.
- Key functions/classes: `get_findings_by_severity`, `get_finding_detail`, `get_scan_report`, `get_recent_alerts`, `generate_remediation_summary`, `role_filter`.
- How it interacts with other files: Called by `service.execute_tools` and selected-item workflows.
- Risks/limitations: `role_filter` is still shallow and marked TODO for fuller ACL-aware retrieval.

### `backend/copilot/prompts.py`

- What changed: Prompts now emphasize canonical internal English, bounded DSPM evidence, no invented facts, no headings, no debug footer.
- Why it changed: The model previously mixed languages and sometimes overstepped evidence.
- Key functions/classes: `ContextBuilder`, `build_answer_messages`, `build_item_answer_messages`, `build_general_chat_messages`, `INTENT_TOOL_MAP`.
- How it interacts with other files: Used by `service.py` and `tools.py` for context/token formatting.
- Risks/limitations: Prompting is still model-dependent for free-form explanations.

### `backend/copilot/guardrails.py`

- What changed: Output cleanup removes tool/source/debug footers, local paths, headings, excessive markdown, and bad language fragments.
- Why it changed: Visible answers had debug footers, local paths, wrong-language boilerplate, and malformed Azerbaijani.
- Key functions/classes: `validate_input`, `validate_output`, `clean_answer_text`, `is_bad_visible_answer`, `fallback_answer`.
- How it interacts with other files: Used by `service.py`, `translator.py`, and tests.
- Risks/limitations: Pattern-based guardrails need updates if new malformed outputs appear.

### `backend/copilot/language.py`

- What changed: Uses the current-message detector and richer intent phrases for Azerbaijani/English messages.
- Why it changed: Small talk, capability, complaint, and DSPM questions were not consistently recognized.
- Key functions/classes: `analyze_message`, `detect_language`, `normalize_message`, `is_dspm_question`.
- How it interacts with other files: Used by planner and service.
- Risks/limitations: Language detection is deterministic and phrase-based, not a full linguistic classifier.

### `backend/copilot/language_detector.py`

- What changed: New detector for `az`, `en`, `ru`, `tr`, and `unknown`, with mojibake repair and explicit language-switch helpers.
- Why it changed: Azerbaijani text and mojibake forms were misclassified.
- Key functions/classes: `detect_language`, `normalize_for_language_detection`, `repair_mojibake`, `is_explicit_english_switch`, `is_explicit_azerbaijani_switch`.
- How it interacts with other files: Used by `language.py`, `service.py`, and `az_vocabulary.py`.
- Risks/limitations: It is optimized for Copilot commands, not general multilingual chat.

### `backend/copilot/translator.py`

- What changed: New final-step Azerbaijani translation pipeline with deterministic translations, local Ollama translation fallback, retry, and safe English fallback note.
- Why it changed: Direct Azerbaijani generation from the local model was unreliable.
- Key functions/classes: `translate_to_azerbaijani`, `deterministic_az_translation`, `LANGUAGE_CAPABILITY_EN`, `AZ_QUALITY_FALLBACK_NOTE`.
- How it interacts with other files: Called by `service._finalize_visible_answer`.
- Risks/limitations: Deterministic coverage is strongest for known Copilot workflows; arbitrary free-form translation may still fall back.

### `backend/copilot/az_vocabulary.py`

- What changed: New Azerbaijani cybersecurity vocabulary, technical term preservation, broken-output fragments, and quality-gate tokenizer.
- Why it changed: The model produced broken Azerbaijani and sometimes mistranslated or lost technical identifiers.
- Key functions/classes: `apply_az_security_vocabulary`, `az_translation_quality_failed`.
- How it interacts with other files: Used by `translator.py` and `guardrails.py`.
- Risks/limitations: The blocklist/allowlist is practical rather than exhaustive.

### `backend/copilot/llm_client.py`

- What changed: `call_ollama` supports JSON mode and optional generation options.
- Why it changed: Planning needs JSON mode; translation benefits from low-temperature options.
- Key functions/classes: `call_ollama`, `stream_ollama`, `check_ollama`, `LLMError`.
- How it interacts with other files: Used by planner, service, translator, and router health.
- Risks/limitations: No remote fallback is active; Ollama availability controls model behavior.

### `backend/copilot/router.py`

- What changed: Provides Copilot API routes and health endpoint.
- Why it changed: Needed structured access from frontend and tests.
- Key functions/classes: `/chat`, `/stream`, `/health`, `/conversations`, `/tools/search-findings`.
- How it interacts with other files: Calls `service.handle_chat`, `service.stream_chat`, `memory`, and `tools`.
- Risks/limitations: Debug search endpoint is analyst-only but should remain clearly separated from user chat.

### `backend/copilot/schemas.py`

- What changed: Defines request/response/source/tool schemas.
- Why it changed: The frontend needs clean answer and metadata separation.
- Key functions/classes: `ChatRequest`, `ChatResponse`, `SourceRef`, `ToolResult`, `HealthResponse`.
- How it interacts with other files: Used across router, service, tools, tests.
- Risks/limitations: `language` currently allows `en`, `az`, and `unknown`; detector internally can identify more languages but response schema is narrower.

### `backend/copilot/memory.py`

- What changed: Stores conversation turns as tenant-scoped JSONL.
- Why it changed: The Copilot needs short conversation history and conversation listing.
- Key functions/classes: `new_conversation_id`, `load_history`, `save_turn`, `list_conversations`, `load_full_conversation`.
- How it interacts with other files: Used by router and service.
- Risks/limitations: Stores answer text; sensitive answer cleanup must happen before saving.

### `backend/copilot/audit.py`

- What changed: Logs sanitized metadata about Copilot interactions.
- Why it changed: Operational visibility without storing full prompts/answers.
- Key functions/classes: `log_interaction`.
- How it interacts with other files: Called by service success/fallback/error paths.
- Risks/limitations: Audit richness is metadata-only by design.

### `backend/copilot/providers/*`

- What changed: No active source files were found in this folder.
- Why it changed: Not applicable.
- Key functions/classes: Not verified; only `__pycache__` files exist.
- How it interacts with other files: No active imports verified from provider source files.
- Risks/limitations: Do not claim OpenRouter/provider abstraction is active from this folder until source files exist.

### `backend/copilot/skills/*`

- What changed: No active source files were found in this folder, only bytecode caches.
- Why it changed: Not applicable.
- Key functions/classes: Not verified from source.
- How it interacts with other files: No active source-level integration verified.
- Risks/limitations: Cached bytecode should not be treated as maintainable implementation.

### `tests/test_copilot_mvp.py`

- What changed: Expanded coverage for planning, workflows, session memory, entity resolution, language switching, Azerbaijani translation, guardrails, and frontend widget presence.
- Why it changed: The Copilot needed regression tests for the exact failures.
- Key functions/classes: Unit and integration-style FastAPI tests.
- How it interacts with other files: Mocks Ollama and uses temporary SQLite database via `DSPM_DB_PATH`.
- Risks/limitations: Some real browser behavior is manually verified outside unittest.

## 24. Known Limitations and Remaining TODOs

| Area | Status | Notes |
| --- | --- | --- |
| PDF/export artifact workflow | Partial | Schema supports `artifact`, but chat PDF generation is not complete. |
| Scan comparison/date range analytics | Limited | Current planning mentions these concepts only partially; rich comparison is not implemented. |
| Role/ACL filtering | Partial | `role_filter` is shallow and marked TODO. |
| Azerbaijani free-form generation | Limited | Deterministic/final translation works for key workflows; arbitrary Azerbaijani may still need fallback. |
| Provider abstraction/OpenRouter | Missing from source | No active provider source files verified. |
| Database connection warnings in tests | Existing issue | Tests pass but warn about unclosed sqlite connections. |
| Rich report formatting | Partial | Needs dedicated artifact/report builder. |
| Frontend artifact rendering | Partial | Chat renders text; artifact link lifecycle needs backend implementation. |

## 25. How to Debug the Copilot

Run the local server:

```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open dashboard:

```text
http://127.0.0.1:8000/dashboard
```

Call Copilot endpoint manually:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/copilot/chat" `
  -Headers @{ Authorization = "Bearer <token>" } `
  -ContentType "application/json" `
  -Body '{"message":"give me last 5 critical alerts"}'
```

Run tests:

```powershell
python -m compileall backend\copilot tests
python -m unittest tests.test_copilot_mvp
```

Check Ollama:

```powershell
Invoke-RestMethod http://localhost:11434/api/tags
```

Useful code inspection commands:

```powershell
rg -n "copilot_route_plan|task_type|last_shown_items|target_reference" backend\copilot
rg -n "get_findings_by_severity|get_finding_detail|read_scan_report" backend
rg -n "copilot" frontend\app.js frontend\index.html frontend\styles.css
```

Debug points:

| Need | Where to inspect |
| --- | --- |
| Planner output | `backend/copilot/planner.py`, service log line `copilot_route_plan` |
| Session context | `data/copilot/<tenant>/session_context/` |
| Conversation history | `data/copilot/<tenant>/conversations/` |
| Latest scan data | `backend/store.py`, `read_scan_report` |
| Tool payload | `backend/copilot/tools.py` |
| Ollama call | `backend/copilot/llm_client.py` |
| Frontend request | `frontend/app.js`, `sendCopilotMessage` logic |

## 26. Developer Handoff Notes

Important rules for the next developer:

- Do not bypass `task_type`.
- Do not let every `critical alert` phrase become a list.
- Do not let details, remediation, or risk explanation return a stale list.
- Do not store raw secrets in session context.
- Do not expose absolute local paths.
- Keep critical list rendering deterministic.
- Use the LLM for explanation, not for counting or inventing evidence.
- Preserve `last_shown_items`; it is the basis for `last critical alert`, `number 2`, and similar follow-ups.
- Keep current-message language detection separate from session language preference.
- Keep canonical English generation plus final Azerbaijani translation; do not return to direct Azerbaijani generation for critical workflows unless a stronger local model is verified.
- Treat OpenRouter/remote providers as not active unless reviewed source code and explicit configuration are added.
- Report/export/PDF should be implemented as a real artifact workflow, not as a text claim.
