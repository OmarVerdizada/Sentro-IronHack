# Gemma3n Runtime Reliability and Proactive Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep deterministic DSPM Copilot routes working when `gemma3n:e4b` is unhealthy, and make proactive alert/status/fallback answers localized and non-LLM-dependent.

**Architecture:** Add a small cached Ollama model-health probe in the local LLM client, route proactive alert and Ollama-status messages deterministically in the contract layer, and render localized safe fallbacks without exposing provider or translation internals. Keep Ollama local-first and only use it for bounded narrative routes.

**Tech Stack:** Python FastAPI backend, existing `unittest` suite, local Ollama via `httpx`, deterministic scan/finding helpers, static docs.

## Global Constraints

- Do not push to GitHub.
- Do not touch `main`.
- Do not add heavy dependencies, vector DB, embeddings, or external translation APIs.
- Automated tests must not require real Ollama or Firecrawl.
- Deterministic DSPM routes must have `provider_call_count == 0`.
- Selected UI language controls final response language for `az`, `en`, and `ru`.
- Do not claim external notification sending unless a real notification system is available.

---

### Task 1: Model Health Probe

**Files:**
- Test: `tests/test_gemma3n_provider_health.py`
- Modify: `backend/copilot/llm_client.py`

**Interfaces:**
- Produces: `ModelHealth(status, model, daemon_reachable, model_present, detail_code)`.
- Produces: `check_ollama_model_health(model_name: str | None = None, ttl_seconds: float = 45.0)`.

- [x] Write failing tests for daemon reachable + `/api/show` ok + tiny generation 500, timeout, and crash text mapping.
- [x] Run test and verify RED.
- [x] Implement cached health check with `/`, `/api/show`, and tiny `/api/generate`.
- [x] Run test and verify GREEN.

### Task 2: Localized Provider/Translation Fallbacks

**Files:**
- Test: `tests/test_provider_failure_localized_fallback.py`
- Test: `tests/test_language_lock_no_bad_prefix.py`
- Modify: `backend/copilot/guardrails.py`
- Modify: `backend/copilot/translator.py`
- Modify: `backend/copilot/service.py`

**Interfaces:**
- Produces: `provider_unavailable_answer(language: str) -> str`.
- Produces: no visible `Azərbaycan dilinə uyğunlaşdırılmış cavab:` prefix.

- [x] Write failing tests for provider exceptions and forbidden strings.
- [x] Run tests and verify RED.
- [x] Replace raw model/translation failure text with localized templates.
- [x] Route provider-dependent fallback through selected language.
- [x] Run tests and verify GREEN.

### Task 3: Proactive Alert Workflow

**Files:**
- Test: `tests/test_proactive_alert_workflow.py`
- Modify: `backend/copilot/intent_router.py`
- Modify: `backend/copilot/structured_queries.py`
- Modify: `backend/copilot/service.py`

**Interfaces:**
- Produces: route intent `proactive_alert_request`.
- Produces: dashboard-based proactive summary from latest scan risk counts and top risk types.

- [x] Write failing tests for Azerbaijani proactive alert, repeated model-unavailable proactive alert, and no external-send claim.
- [x] Run tests and verify RED.
- [x] Add deterministic proactive intent matching.
- [x] Render localized proactive summaries without provider calls.
- [x] Run tests and verify GREEN.

### Task 4: Ollama Status Meta Handling

**Files:**
- Test: `tests/test_ollama_status_meta_handling.py`
- Modify: `backend/copilot/intent_router.py`
- Modify: `backend/copilot/service.py`

**Interfaces:**
- Produces: route intent `ollama_status_meta`.
- Consumes: `check_ollama_model_health()`.

- [x] Write failing tests for `Ollama is running.` with no finding retrieval and localized daemon-vs-model explanation.
- [x] Run tests and verify RED.
- [x] Add deterministic route and localized renderer.
- [x] Run tests and verify GREEN.

### Task 5: Docs and Verification

**Files:**
- Create: `docs/gemma3n_runtime_reliability_and_proactive_alert_fix.md`
- Create: `docs/ollama_gemma3n_troubleshooting_windows.md`

- [x] Add documentation and troubleshooting notes.
- [x] Run targeted tests from the task prompt.
- [x] Run `python -m compileall backend/copilot`.
- [x] Run `python -m unittest discover tests`.
- [x] Run static searches for forbidden strings and new health/proactive hooks.
- [x] Stage relevant files only.
- [x] Commit locally with `Fix gemma3n provider fallback and proactive alerts`.
- [x] Do not push.

