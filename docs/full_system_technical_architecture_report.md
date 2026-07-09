# DSPM System Technical Architecture Report

## 1. Executive summary

This repository is a local-first DSPM platform with three main runtime layers:

1. a scan pipeline that collects file/share records, classifies sensitive content, evaluates access risk, and produces a scan report;
2. a FastAPI backend that exposes auth, tenant, scan, alert, vault, audit, and Copilot APIs;
3. a static frontend that consumes those APIs directly without a frontend build step.

The current Copilot architecture is not a general-purpose agent. It is a constrained DSPM assistant built around deterministic routing, allowlisted backend tools, session-scoped memory, output masking, and selective local-model use through Ollama. The code and latest compact docs consistently reinforce the same safety boundary: runtime Copilot users do not get arbitrary shell, Git, file, browser, MCP, or code-execution access.

## 2. System purpose: what this DSPM platform does

The platform scans local paths, SMB shares, and WinRM-reachable Windows endpoints for sensitive data exposure. It classifies content, inspects permissions, scores risk, stores scan history, and presents findings through dashboard APIs and a constrained Copilot chat layer.

In code terms, the product exists to answer these operational questions:

- what sensitive files or records were found;
- why they are risky;
- who can access them;
- how risk changed across scans;
- what remediation steps are appropriate.

## 3. High-level architecture diagram in text

```text
CLI / Browser UI
    |
    v
main.py ------------------------------> FastAPI backend (backend/app.py)
    |                                         |
    |                                         +--> auth/security (backend/security.py)
    |                                         +--> SQLite + JSON persistence (backend/store.py, data/reports)
    |                                         +--> jobs / alerts / vault
    |                                         +--> Copilot API (backend/copilot/router.py)
    |
    v
DSPMDiscoveryEngine (discovery/discovery_engine.py)
    |
    +--> collectors/file_scanner.py
    +--> collectors/smb_scanner.py
    +--> collectors/winrm_endpoint_scanner.py
    |
    +--> classification/regex_classifier.py
    +--> classification/ml_classifier.py
    +--> permissions/acl_analyzer.py
    +--> risk/risk_engine.py
    |
    v
Scan report
    |
    +--> SQLite history + audit + alerts
    +--> JSON report artifacts
    +--> dashboard APIs
    +--> Copilot deterministic tools / structured answers
```

## 4. Repository/folder map: important folders and why they exist

| Folder | Why it exists |
|---|---|
| `backend/` | FastAPI app, auth, storage, jobs, alerts, vault, Copilot services. |
| `backend/copilot/` | DSPM Copilot routing, planning, tools, rendering, guardrails, session state, audit. |
| `collectors/` | Evidence collection from local files, SMB shares, and WinRM endpoints. |
| `classification/` | Sensitive-data detectors: regex rules plus optional ML/heuristic context tagging. |
| `permissions/` | ACL risk analysis. |
| `risk/` | Risk scoring, reasons, recommendations, and remediation metadata. |
| `discovery/` | Scan orchestration layer that ties collectors, classifiers, permissions, and risk together. |
| `frontend/` | Static HTML/CSS/JS UI served directly by FastAPI. |
| `tests/` | Regression coverage for scans, backend APIs, Copilot routing, language lock, remediation, session memory, and frontend contract behavior. |
| `data/` | Runtime database and report artifacts. |
| `docs/` | Current implementation and repair reports. |
| `_generated/` | Compact architecture/project context used as low-token project memory. |

## 5. Scan pipeline

### Purpose

Turn filesystem/share/endpoint inputs into normalized file records, classify sensitive signals, analyze access, score risk, and persist a tenant-scoped report.

### Main files

- `discovery/discovery_engine.py`
- `collectors/file_scanner.py`
- `collectors/smb_scanner.py`
- `collectors/winrm_endpoint_scanner.py`
- `classification/regex_classifier.py`
- `classification/ml_classifier.py`
- `permissions/acl_analyzer.py`
- `risk/risk_engine.py`

### Key functions/classes

- `ScanConfig`, `ScanSummary`, `ScanReport`, `DSPMDiscoveryEngine.run()`
- `scan_directory()`, `normalize_records()`
- `SMBScanner.scan()`, `SMBScanner.test_connection()`
- `WinRMEndpointScanner.scan()`, `activate_winrm()`, `test_connection()`
- `classify_content(...)` in `classification/regex_classifier.py`
- `classify_with_ml(...)` in `classification/ml_classifier.py`
- `analyze_acl(...)`
- `calculate_risk(...)`

### Inputs

- scan configuration from CLI or API;
- local path or SMB server/share configuration;
- WinRM endpoint configuration;
- raw file content when readable;
- file metadata and ACL data.

### Outputs

- normalized file records;
- findings list per file;
- permission assessment;
- risk assessment with `score`, `level`, `reasons`, `dlp_recommendations`, and `remediation`;
- scan summary and final report.

### How it connects to other parts

- `main.py` and `backend/app.py` both instantiate `DSPMDiscoveryEngine`.
- backend persistence stores the final report and exposes it to dashboard/Copilot tools.
- alerts are derived from the stored report.
- Copilot tools query stored reports rather than rescanning.

### Risks/constraints

- protected/encrypted/unreadable content is treated conservatively and elevated in risk;
- SMB owner/ACL resolution can fail partially and is tracked in diagnostics;
- scan quality depends on readable content and available ACL visibility;
- no external SaaS processing is confirmed in the code inspected.

### Pipeline detail

#### Collectors

- `file_scanner.py` handles local directory scans and normalizes file records. It maintains explicit extension sets such as `TEXT_EXTENSIONS`, `SCANNABLE_EXTENSIONS`, `ARCHIVE_EXTENSIONS`, and `PROTECTED_CONTENT_EXTENSIONS`.
- `smb_scanner.py` handles SMB traversal and ACL/owner capture. It tracks `last_scan_diagnostics`.
- `winrm_endpoint_scanner.py` handles endpoint activation/testing and endpoint scans.

#### Classifiers

- `regex_classifier.py` defines `DetectionRule` and a large static rule set for secrets and structured identifiers.
- `ml_classifier.py` adds context findings such as finance, HR, PHI, customer data, and source-code context. The file indicates heuristic fallback when spaCy is unavailable.

#### Permissions

- `permissions/acl_analyzer.py` returns `score`, `wide_access`, `writable`, `privileged_access`, and `issues`.

#### Risk engine

- `risk/risk_engine.py` combines finding severity weights, filename/path keywords, extension risk, ACL scores, protected-content status, and SMB exposure into a bounded `0-100` score.
- The engine also produces remediation metadata with SLA, owner, status, and action lists.

#### Report output

- `discovery_engine.py` produces a `ScanReport`.
- `backend/app.py` persists report history and also writes report artifacts under `data/reports`.

## 6. Data model and storage

### Purpose

Provide local persistence for tenant-scoped scans, alerts, audit events, users, secrets, and related operational state.

### Main files

- `backend/store.py`
- `backend/vault.py`
- `data/`

### Key functions/classes

- `init_db()`
- `save_scan_history()`, `read_scan_history()`, `read_scan_report()`
- `audit()`, `read_audit_log()`
- `save_alerts()`, `read_alerts()`
- `create_tenant()`, `create_user()`
- `save_secret()`, `read_secret()`
- `CredentialVault.store()`, `resolve()`, `delete()`

### Inputs

- scan reports;
- auth/user/tenant state;
- encrypted credential payloads;
- Copilot and system audit events;
- alert payloads.

### Outputs

- SQLite rows for operational state;
- report JSON artifacts on disk;
- encrypted stored secrets.

### How it connects to other parts

- backend APIs read/write storage directly;
- Copilot tools use `read_scan_report`, `read_scan_history`, `read_alerts`, and `read_audit_log`;
- vault encrypts secret material before writing to `secrets`.

### Risks/constraints

- local-only persistence means deployment and backup are operational concerns outside the code shown;
- raw secret leakage is mitigated by encryption plus Copilot masking layers, but any reporting path must still avoid accidental disclosure.

### SQLite

`backend/store.py` creates these tables in inspected code:

- `scan_reports`
- `audit_events`
- `secrets`
- `alert_events`
- `login_failures`
- `revoked_tokens`
- `users`
- `tenants`

A legacy `audit_log` mirror is also still created and written.

### Reports JSON

- `backend/app.py` writes report artifacts to `data/reports`.
- Exact artifact schema beyond the stored report dict was not fully confirmed from the inspected code path.

### Tenants / users / scans / audit

- tenant scoping is pervasive in storage calls;
- users belong to tenants;
- scans are saved by tenant and read back by tenant;
- audit entries store structured `detail` payloads.

### What is a finding, file, detection, alert

- **file**: a normalized scanned record with path/name/source/share/metadata/findings/permissions/risk.
- **finding**: a detected sensitive signal or contextual risk inside a file, usually with `type`, `risk`, `description`, and `count`.
- **detection**: not a first-class storage table in inspected code; effectively the detection event represented by an item in a file’s `findings` list.
- **alert**: a derived event stored in `alert_events`; `backend/alerts.py` currently creates at least a critical-summary alert when a report has critical findings.

## 7. Backend API

### Purpose

Expose scans, reports, users, tenants, auth, alerts, audit, vault-backed credentials, endpoint operations, and Copilot chat to the frontend and CLI users.

### Main files

- `backend/app.py`
- `backend/security.py`
- `backend/jobs.py`
- `backend/alerts.py`
- `backend/vault.py`
- `backend/copilot/router.py`

### Key functions/classes

- `FastAPI(...)` app in `backend/app.py`
- `Principal`, `require_principal()`, `require_role()`, `create_token()`, `verify_token()`
- `create_scan_job()`, `get_job()`, `cancel_job()`
- `evaluate_alerts()`
- `CredentialVault`

### Inputs

- HTTP requests from frontend;
- JWT or tenant API key auth;
- scan payloads and connection configs.

### Outputs

- JSON API responses;
- static pages;
- background job status;
- persisted reports and alerts.

### How it connects to other parts

- mounts static frontend;
- includes Copilot router;
- launches background session-context sweeper;
- delegates scans to discovery engine or jobs layer.

### Risks/constraints

- tenant scoping must be preserved across all reads/writes;
- admin tenant switching exists for JWT users via header, but API keys cannot pivot tenant;
- default local admin creation exists unless production env requires explicit setup.

### FastAPI routes

Inspected route map shows:

- pages: `/`, `/login`, `/register`, `/profile`, `/dashboard`
- health/config: `/api/health`, `/api/risk-rules`
- auth/profile/users/tenants/API keys
- credentials/vault-related routes
- connection test and WinRM activation/repair routes
- scan routes: `/api/scan`, `/api/endpoint/scan`, `/api/scans/{job_id}`, cancel
- history/report routes
- audit route
- executive dashboard route
- DLP policy route
- Copilot routes under `/api/v1/copilot`

### Auth/security

- JWT bearer auth is implemented in `backend/security.py`.
- Tenant-scoped API keys are also supported.
- Password hashing uses PBKDF2-SHA256.
- Token revocation and login-failure tracking are persisted in SQLite.

### Tenant scoping

- `Principal` carries `subject`, `role`, and `tenant_id`.
- store reads/writes are tenant-scoped.
- admin tenant override via header is implemented in auth logic.

### Jobs

- `backend/jobs.py` runs scans in a `ThreadPoolExecutor`.
- `ScanJob` tracks status, progress, result, error, and cancellation.
- queue caps are enforced globally and per tenant.

### Alerts

- `backend/alerts.py` evaluates stored report summaries and persists alerts.
- optional webhook delivery is supported via environment variable.

### Vault

- `backend/vault.py` encrypts secret values using Fernet with a PBKDF2-derived key.
- local mode persists the vault key on disk; production requires env-provided key.

## 8. Frontend

### Purpose

Provide a static dashboard and Copilot interface for scan operations, reporting, and operational follow-up.

### Main files

- `frontend/index.html`
- `frontend/app.js`
- `frontend/styles.css`
- `frontend/login.html`, `frontend/register.html`, `frontend/profile.html`

### Key functions/classes

- no framework classes are confirmed;
- behavior is implemented in plain browser JavaScript in `frontend/app.js`.

### Inputs

- REST API responses from FastAPI;
- user auth tokens and chat selections from browser state.

### Outputs

- dashboard views;
- scan controls;
- Copilot chat messages;
- report/export interactions.

### How it connects to other parts

- `backend/app.py` serves static files with `app.mount("/static", StaticFiles(...))`;
- the frontend calls backend APIs directly, including `/api/v1/copilot/chat`.

### Risks/constraints

- large `app.js` and `styles.css` indicate a monolithic static UI surface;
- no client-side build step means runtime simplicity, but also fewer modularity guarantees.

### Pages

Inspected files confirm dedicated login, register, profile, and main dashboard pages.

### Dashboard behavior

`frontend/app.js` handles:

- auth/session behavior;
- dashboard data fetches;
- scan actions;
- insights fetch/dismiss/action;
- report and posture-related UI updates.

### Chat UI

`frontend/index.html` includes a Copilot widget/popup.

`frontend/app.js` stores:

- selected chat language in local storage;
- conversation id in session storage;
- chat requests sent to `/api/v1/copilot/chat`.

### No build step

Confirmed from the repository structure and static serving pattern. No React/Vue/TypeScript build pipeline was inspected.

## 9. Copilot architecture

### Purpose

Answer DSPM questions safely using deterministic routes first, structured backend retrieval second, and local-model help only where allowed.

### Main files

- `backend/copilot/router.py`
- `backend/copilot/service.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/planner.py`
- `backend/copilot/tools.py`
- `backend/copilot/structured_queries.py`
- `backend/copilot/skill_renderers.py`
- `backend/copilot/remediation_policy.py`
- `backend/copilot/session_context.py`
- `backend/copilot/guardrails.py`
- `backend/copilot/answer_validator.py`
- `backend/copilot/language_validator.py`
- `backend/copilot/audit.py`

### Key functions/classes

- `handle_chat()`, `_handle_chat_impl()`, `stream_chat()`
- `route_message()`
- `heuristic_plan()`, `plan_request()`
- allowlisted tool functions in `service.py` and `tools.py`
- `count_findings()`, `filter_findings()`, `compare_findings()`, `summarize_risks()`
- `build_context()`, `load_session_context()`, `save_session_context()`
- `validate_contract_answer()`, `safe_fallback_for_route()`
- `ensure_final_response_language()`

### Inputs

- user message;
- selected language and session context;
- latest scan report / scan history / alerts / audit evidence.

### Outputs

- final answer text;
- sources list;
- session context updates;
- audit records.

### How it connects to other parts

- reads only backend DSPM evidence via allowlisted tool calls;
- writes session context under `data/copilot/...`;
- logs audit events into store;
- optionally calls local Ollama for structured planning or final generation.

### Risks/constraints

- safety depends on maintaining tool allowlists and deterministic fast paths;
- language quality is constrained by deterministic localization and local-model reliability;
- the design intentionally refuses general agent capabilities.

### Router

`backend/copilot/router.py` exposes:

- `POST /chat`
- `POST /stream`
- `GET /health`
- conversation history endpoints
- insights endpoints
- artifact fetch endpoint
- a debug search-findings route gated by `COPILOT_ENABLE_DEBUG_TOOLS`

### Service flow

`backend/copilot/service.py` is the orchestration layer. It owns the top-level tool registry, route execution, session/audit integration, and final language enforcement.

### Language detection

- `intent_router.py` determines a response language from explicit instructions, Azerbaijani characters/signal words, and lock state.
- `session_context.py` persists `selected_language`, `response_language`, and `language_source`.
- `language_validator.py` is the terminal Azerbaijani enforcement layer.

### Intent router

`route_message()` handles deterministic routes for:

- greeting and status;
- capability help;
- complaint/correction/meta style replies;
- arithmetic fast path;
- count/list/comparison/remediation/posture/compliance patterns;
- severity distribution;
- general non-DSPM questions;
- fallback legacy route.

### Structured AI planner

`planner.py` has two layers:

- heuristic planner for trusted deterministic tasks;
- structured planner path that may call Ollama in JSON mode and validate the returned decision.

Planner output is constrained through `PLANNER_ALLOWED_TOOLS`, explicit task mapping, and rejection/fallback logic.

### Tools / structured queries

- `structured_queries.py` performs deterministic count/list/compare/summary operations over stored reports.
- `tools.py` shapes tenant-scoped tool results and source references for Copilot consumption.

### Retrieval gate

The code inspected shows a strong distinction between:

- no-retrieval deterministic responses;
- deterministic retrieval from latest scan/history;
- provider-allowed but still non-arbitrary routes.

The compact docs and planner code both confirm that obvious fast paths should bypass the planner/provider.

### Renderers

`skill_renderers.py` was not fully opened in this turn, but test coverage and service wiring confirm dedicated deterministic renderers for summaries, finding details, remediation, risk explanation, trend/compliance/posture outputs, and list-plus-remediation flows.

### Guardrails / masking

`guardrails.py` contains:

- fallback/provide-unavailable messages by language;
- prompt-injection detection patterns;
- cleanup patterns for visible failure text and formatting noise;
- path and credential masking.

### Session memory

`session_context.py` stores sanitized, TTL-bound conversation context including shown items, avoided IDs, previous answer metadata, and language state.

### Audit

`audit.py` builds structured audit metadata including:

- intent/task/language;
- tool and skill names;
- provider call counts;
- elapsed timing buckets;
- translation/planner/language-validation flags.

## 10. Copilot request lifecycle

### From user message to final answer

1. request enters `backend/copilot/router.py`;
2. `service.handle_chat()` wraps `_handle_chat_impl()`;
3. session context is loaded if a conversation id exists;
4. deterministic routing and special-case repairs are attempted first;
5. if needed, planner selects a structured task;
6. allowlisted tools query stored DSPM evidence;
7. deterministic renderer or limited provider finalization produces answer text;
8. answer validator and masking run;
9. terminal language validator runs;
10. session context and audit are persisted.

### What stays deterministic

Confirmed deterministic areas include:

- greetings/small talk/meta/capability responses;
- arithmetic;
- many count/list/severity-distribution routes;
- structured report operations over stored scan data;
- type-aware remediation rendering;
- final Azerbaijani language lock enforcement;
- previous-answer re-render and complaint repair according to latest compact docs.

### What goes to AI planner

- requests that are not trusted fast paths;
- ambiguous/compound/follow-up cases where structured planning helps;
- only through validated structured JSON planning.

### When provider/Ollama is used

- structured planner path in `plan_request()` when `should_use_ai_planner(...)` returns true;
- local-model final generation on provider-allowed routes in service flow;
- not confirmed that translation is always model-backed, but audit fields include `translator_called`, and compact docs emphasize avoiding unnecessary translation calls on deterministic paths.

## 11. Tool registry and safety model

### Purpose

Allow Copilot to answer DSPM questions from bounded internal evidence without turning it into a general executor.

### Main files

- `backend/copilot/service.py`
- `backend/copilot/tools.py`
- `backend/copilot/planner.py`

### What tools exist

The inspected `TOOL_REGISTRY` in `service.py` contains only backend DSPM tools such as:

- executive dashboard
- scan history / scan report
- search findings
- findings by severity
- high-risk assets
- asset risk explanation
- recent alerts
- audit search
- remediation summary
- finding detail
- scan comparison
- finding history
- remediation status
- severity distribution
- compliance mapping/report
- posture score
- trend analysis

### Why arbitrary shell/Git/file/browser/code tools are forbidden

The code and latest docs consistently implement Copilot as a tenant-scoped DSPM assistant. Allowing arbitrary execution would break:

- tenant isolation;
- local secret safety;
- evidence-backed answer guarantees;
- deterministic regression coverage;
- the explicit project rule that runtime Copilot users must never get those capabilities.

### How hallucination is prevented

The architecture uses multiple controls:

- deterministic routing for obvious requests;
- allowlisted planner tools;
- tenant-scoped storage reads only;
- `SourceRef` tracking in tool results;
- answer validation against route contracts;
- session context sanitation;
- language/fallback validators;
- no arbitrary external retrieval confirmed in inspected runtime paths.

## 12. Conversation memory

### What is stored

From `session_context.py`, stored context includes at least:

- conversation metadata and timestamps;
- selected/response language and source;
- last task type / result type;
- last shown items;
- avoided item ids;
- current item / selection context;
- previous answer metadata;
- compact extracted entities/actions.

### Why it is stored

- support follow-ups like "another one", "this finding", "what should I do now";
- preserve language lock;
- avoid repeating already shown items;
- re-render previous answers safely without fresh retrieval.

### What must never be stored

The sanitizer removes or compresses:

- full local file paths;
- inline credential-like values;
- excessive raw text.

The intended boundary is safe identifiers and summaries, not raw secrets or broad local filesystem disclosure.

## 13. Language system

### Purpose

Support Azerbaijani, English, and partial Russian while keeping deterministic routes professional and consistent.

### Main files

- `backend/copilot/intent_router.py`
- `backend/copilot/language_validator.py`
- `backend/copilot/guardrails.py`
- `backend/copilot/answer_validator.py`

### Azerbaijani / English / Russian handling

- router chooses or respects selected language;
- session context persists the choice;
- deterministic fallbacks exist in all three languages;
- Azerbaijani gets the strongest terminal enforcement and ASCII-AZ polish;
- compact docs state Russian parity is partial.

### Language validator

`language_validator.py`:

- fixes a known set of ASCII Azerbaijani prose tokens;
- detects English fallback paragraphs under Azerbaijani lock;
- returns a safe Azerbaijani fallback if a full English paragraph survives.

### Known language constraints

- full Russian re-render parity is not confirmed;
- some older mojibake remains in code/comments/strings outside the fixed deterministic paths, as also noted in the latest real-conversation fix report.

## 14. Remediation system

### Purpose

Produce evidence-based, type-aware remediation instead of generic advice.

### Main files

- `backend/copilot/remediation_policy.py`
- `risk/risk_engine.py`
- `backend/copilot/skill_renderers.py`

### Key functions/classes

- `categorize_risk_types()`
- `build_remediation_steps_for_types()`
- `remediation_checklist()`
- `_build_remediation(...)` in risk engine

### Type-aware remediation

`remediation_policy.py` explicitly separates:

- credential types
- personal types
- financial types
- confidential types
- context/ML-related types
- unknown types

### Credential vs PII vs financial vs context risks

- credentials: revoke/rotate/remove from file/update dependent services;
- personal data: minimize/mask/review sharing and retention;
- financial data: mask or tokenize and review PCI/banking compliance impact;
- confidential data: confirm classification, label/DLP, remove from public locations;
- context risks: owner review, least privilege, retention/governance;
- unknown: verify first, then restrict/minimize.

## 15. Performance model

### Fast paths

- deterministic router responses;
- structured count/list/summary queries on latest report;
- type-aware remediation renderers;
- no-provider small-talk/contract routes confirmed by tests and compact docs.

### Slow paths

- full scans;
- SMB/WinRM enumeration;
- planner/final-provider model calls;
- report export paths;
- history/trend/comparison queries over multiple scans.

### Provider calls

- planner JSON calls are bounded and validated;
- final provider calls are route-dependent;
- audit tracks planner/final call counts separately.

### Translation calls

- audit tracks `translator_called`;
- latest docs explicitly call out removing unnecessary translation/provider calls on deterministic routes.

### Likely bottlenecks

- endpoint and SMB collection;
- large local scan volume;
- local model responsiveness;
- monolithic frontend asset size;
- SQLite contention under heavier concurrent usage is possible but not confirmed as a present issue.

## 16. Testing architecture

### Purpose

Protect deterministic routing, safety boundaries, regression fixes, and frontend/backend contracts.

### Main files

- `tests/` suite

### Main test groups

Inspected test names show coverage for:

- AI planner fast-path preservation and structured decisions;
- language selector and language lock;
- current real conversation regressions;
- complaint/follow-up/session-selection behavior;
- deterministic remediation type mapping;
- random and next-unshown finding selection;
- provider failure localized fallback;
- retrieval gate safety;
- workflow/renderer outputs;
- trend analysis;
- zero-provider small talk;
- frontend widget/backend contract behavior.

### What behavior is protected

- deterministic routes must stay deterministic;
- provider should not be called for obvious fast paths;
- language choice must persist and be audited;
- remediation text must stay type-aware;
- session follow-up context must stay safe and precise;
- current Prompt 27 and real-conversation repair baselines must not regress.

## 17. Security/privacy constraints

### Local-only

The inspected architecture is local-first: local FastAPI app, local SQLite, local static frontend, and local Ollama integration.

### No raw secrets

- vault encrypts credential storage;
- Copilot masking and validators prevent visible secret output;
- session context sanitizes credential-like text.

### No chain-of-thought

`guardrails.py` contains explicit injection/reasoning exposure patterns blocking requests to reveal hidden instructions or reasoning.

### Tenant isolation

- `Principal.tenant_id` is central to auth and storage access;
- report, audit, alert, and secret reads are tenant-scoped;
- API keys cannot tenant-pivot.

## 18. Current completed repair state

### Prompt 27

Not confirmed from code alone as a named in-repo artifact. The safe code-backed statement is that the latest compact docs and fix report define a baseline of completed Copilot routing, remediation, and language-repair work that should not regress.

### Real-conversation fix report

`docs/current_real_conversation_failure_fix_report.md` says the current baseline includes:

- suffix-tolerant severity parsing;
- deterministic count routes using structured count sources;
- deterministic complaint/meta/count-conflict handling;
- explicit selected-item reference requirement for selected-finding routes;
- native Azerbaijani deterministic rendering for fixed paths;
- deterministic single-finding step-by-step remediation path;
- severity-distribution wording fixes;
- validator adjustments for count-style risk-type wording.

### What is now baseline and must not regress

- obvious count/list/remediation fast paths;
- selected-item reference discipline;
- Azerbaijani language lock at final output;
- type-aware remediation;
- no runtime exposure of arbitrary execution tools.

## 19. Existing limitations / open gaps

Only latest compact docs plus inspected code support these statements:

- deterministic routes can still over-block planner usefulness at some edges; compact docs say to keep watching edge cases;
- random/single/next-unshown selection is implemented but still listed for edge-case monitoring;
- Russian support is partial compared with Azerbaijani/English;
- some older mojibake remains outside the repaired deterministic paths;
- final exact confidence policy for planner vs clarifying question is still an open question in compact docs;
- taxonomy drift risk remains when new detector types appear and remediation mappings need updates.

## 20. Recommended next improvement areas

These are incremental, not rewrite proposals:

1. Continue narrowing deterministic-route edge cases where planner is unnecessarily bypassed or overly blocked.
2. Finish Russian parity for deterministic renderer/fallback quality if that language is a real product requirement.
3. Keep remediation taxonomy synchronized with any new classifier finding types.
4. Reduce legacy mojibake in user-visible strings that are outside the already-fixed paths.
5. Break down large frontend and Copilot service modules when change risk justifies it; the current architecture works, but some files are already very large.
6. Strengthen report-artifact schema documentation in code or docs; the runtime behavior is clear, but artifact structure was only partially confirmed from inspected paths.

## Subsystem reference sheets

### Backend app

- Purpose: serve UI and APIs, orchestrate scans and persistence.
- Main files: `backend/app.py`
- Key functions/classes: `FastAPI`, route handlers, `_persist_scan(...)`
- Inputs: HTTP requests, scan payloads, auth context
- Outputs: JSON responses, stored scans, report artifacts
- How it connects: calls security, jobs, vault, discovery engine, Copilot router
- Risks/constraints: tenant isolation, local-only runtime, route sprawl in one module

### Discovery engine

- Purpose: convert scan config into a scored report
- Main files: `discovery/discovery_engine.py`
- Key functions/classes: `DSPMDiscoveryEngine`, `ScanConfig`, `ScanReport`
- Inputs: local/SMB/WinRM scan config and collected records
- Outputs: normalized files + summary report
- How it connects: called by CLI and backend APIs
- Risks/constraints: partial content visibility, collector-specific failure modes

### Storage/vault

- Purpose: persist state locally and encrypt credentials
- Main files: `backend/store.py`, `backend/vault.py`
- Key functions/classes: `save_scan_history`, `read_scan_report`, `audit`, `CredentialVault`
- Inputs: reports, alerts, audit entries, credentials
- Outputs: SQLite rows, encrypted secret values, report JSON artifacts
- How it connects: used by backend and Copilot tools
- Risks/constraints: local disk security and operational backup are external concerns

### Copilot

- Purpose: provide safe DSPM Q&A over stored evidence
- Main files: `backend/copilot/service.py` and related modules
- Key functions/classes: `handle_chat`, `route_message`, `plan_request`, tool functions, validators
- Inputs: user message, selected language, session context, stored evidence
- Outputs: final answer text, sources, audit, updated session context
- How it connects: reads backend store evidence only; optionally uses local Ollama
- Risks/constraints: must preserve deterministic safety boundaries and language quality

### Frontend

- Purpose: browser UI for scans, dashboard, and Copilot
- Main files: `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`
- Key functions/classes: plain JS event/data handlers
- Inputs: backend JSON APIs and browser storage
- Outputs: dashboard UI and chat interactions
- How it connects: served statically by FastAPI
- Risks/constraints: large static JS/CSS files, no module build system
