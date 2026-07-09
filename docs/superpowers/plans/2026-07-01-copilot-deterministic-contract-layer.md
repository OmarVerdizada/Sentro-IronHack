# Copilot Deterministic Contract Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a minimal deterministic contract layer to the DSPM Copilot so routing, structured counts/lists, validation, capability answers, and masking are grounded before Ollama is used.

**Architecture:** Keep the existing Copilot backend, session context, tools, and Ollama client. Add focused modules for routing, structured queries, capability registry, masking, and answer validation, then integrate them as a light pre-route in `backend/copilot/service.py`.

**Tech Stack:** Python, FastAPI backend, existing unittest suite, local Ollama via `backend/copilot/llm_client.py`.

## Global Constraints

- Default response language follows the current user message, with explicit session language locks respected until the user switches again.
- Do not replace Ollama, add remote providers, add vector DBs, or add heavy dependencies.
- Do not let the LLM count, filter, sort, or select findings.
- Do not use RAG/provider for greeting, capability, complaint, correction, meta, or count routes.
- Do not hardcode finding counts such as `13 MEDIUM findings`.
- Do not log or return raw secrets, API keys, passwords, tokens, private keys, emails, or local absolute paths.

---

### Task 1: Contract Router Tests

**Files:**
- Test: `tests/test_copilot_contract_layer.py`
- Create: `backend/copilot/intent_router.py`

**Interfaces:**
- Produces: `route_message(message: str, context: Mapping[str, Any] | None = None) -> IntentRoute`
- Produces: `IntentRoute.intent`, `language`, `entities`, `needs_structured_query`, `retrieval_allowed`, `provider_allowed`

- [ ] Write failing tests for current-message language, explicit language locks, greeting, capability, complaint, meta, count, filter, compare, remediation, compliance, report/export, and clarification follow-up.
- [ ] Run `python -m unittest tests.test_copilot_contract_layer.CopilotIntentRouterTests` and verify missing module failure.
- [ ] Implement `intent_router.py` with deterministic regex/normalization rules only.
- [ ] Re-run the router tests and verify they pass.

### Task 2: Structured Query Tests

**Files:**
- Test: `tests/test_copilot_contract_layer.py`
- Create: `backend/copilot/structured_queries.py`

**Interfaces:**
- Produces: `count_findings(report, severity=None, risk_type=None) -> dict`
- Produces: `filter_findings(report, severity=None, risk_type=None, limit=None, sort_by="risk_score") -> dict`
- Produces: `compare_findings(current_report, previous_report, severity=None) -> dict`
- Produces: `summarize_risks(report) -> dict`

- [ ] Add tests using synthetic scan reports with CRITICAL/HIGH/MEDIUM/LOW findings.
- [ ] Verify counts come from data and lists are sorted deterministically.
- [ ] Verify compare returns added/resolved/persisting finding names without LLM.
- [ ] Implement pure structured query functions.
- [ ] Re-run focused tests.

### Task 3: Capability, Masking, and Validation Tests

**Files:**
- Test: `tests/test_copilot_contract_layer.py`
- Create: `backend/copilot/capability_registry.py`
- Create: `backend/copilot/masking.py`
- Create: `backend/copilot/answer_validator.py`
- Modify: `backend/copilot/guardrails.py`

**Interfaces:**
- Produces: `render_capabilities(language: str) -> str`
- Produces: `mask_sensitive_text(value: str) -> str`
- Produces: `validate_contract_answer(route, answer, payload=None) -> ValidationResult`
- Produces: `safe_fallback_for_route(route, payload=None) -> str`

- [ ] Add tests for capability text from registry, email/API key/token/password/private key masking, wrong-language boilerplate, count/list mismatch, random findings in complaint/meta answers, and safe fallback.
- [ ] Verify tests fail before implementation.
- [ ] Implement modules with no external dependencies.
- [ ] Wire masking helper into guardrail cleanup where safe.
- [ ] Re-run focused tests.

### Task 4: Service Integration Tests

**Files:**
- Test: `tests/test_copilot_contract_integration.py`
- Modify: `backend/copilot/service.py`

**Interfaces:**
- Consumes: `route_message`, structured query functions, validator, capability renderer, session context.
- Produces: `ChatResponse.answer`, `intent`, `language`, `tools_used`, `metadata.contract_route`

- [ ] Add regression tests for the known bad transcript: greeting, count, top critical list, complaint/meta, and capability routes must not call provider/tools when forbidden.
- [ ] Verify tests fail on current service behavior.
- [ ] Add light pre-route in `chat()` before legacy planner branches.
- [ ] Use existing scan report loader through bounded structured queries.
- [ ] Validate deterministic answers before returning.
- [ ] Re-run integration tests.

### Task 5: Verification and Review

**Files:**
- Review all changed files.

- [ ] Run focused contract tests.
- [ ] Run `python -m unittest discover tests`.
- [ ] Inspect `git diff -- backend/copilot tests docs/superpowers/plans`.
- [ ] Perform code review pass using the requesting/receiving review workflow.
- [ ] Report verification evidence and remaining TODOs.
