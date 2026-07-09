# Gemma3n Model and Copilot Language Selector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `gemma3n:e4b` the default local Ollama model and add a chat language selector whose selected language controls Copilot responses for the session.

**Architecture:** Keep the existing FastAPI/static-frontend architecture. Add a small selected-language contract to the schema/router/service path, reuse session context for persistence, extend deterministic renderers for `az`, `en`, and `ru`, and keep Ollama as the local provider for bounded narrative routes only.

**Tech Stack:** Python FastAPI backend, Pydantic schemas, static HTML/CSS/JS frontend, existing `unittest` suite, local Ollama via `backend/copilot/llm_client.py`.

## Global Constraints

- Do not push to GitHub.
- Do not touch `main`.
- Do not merge, rebase, or force push.
- Do not add heavy dependencies, external translation APIs, vector DBs, or embeddings.
- Automated tests must not require real Ollama.
- Runtime users must not receive arbitrary shell, file, Git, browser, MCP, Firecrawl, or coding-agent tools.
- Never expose chain-of-thought, raw prompts, API keys, private keys, JWTs, passwords, or connection strings.
- Deterministic count/list/compare routes remain zero-provider-call.
- Selected UI language overrides automatic language detection for final response language.
- Supported selected languages are exactly `az`, `en`, and `ru`.

---

### Task 1: Model Profile Tests and Defaults

**Files:**
- Test: `tests/test_gemma3n_model_profile.py`
- Modify: `backend/copilot/llm_client.py`
- Modify: `.env.example`
- Later doc: `docs/gemma3n_e4b_language_selector_integration.md`

**Interfaces:**
- Produces: `OLLAMA_MODEL == "gemma3n:e4b"` by default.
- Produces: bounded defaults `OLLAMA_NUM_PREDICT=512`, `OLLAMA_TIMEOUT=35`, `OLLAMA_MAX_CONCURRENT=1`.

- [x] Write failing tests asserting the default model/profile and `.env.example` values.
- [x] Run `python -m unittest tests.test_gemma3n_model_profile -v` and confirm the old `qwen3:1.7b` default fails.
- [x] Change `llm_client.py` defaults to `gemma3n:e4b`, `512`, `35`, `1`.
- [x] Update `.env.example` comments and values.
- [x] Re-run `python -m unittest tests.test_gemma3n_model_profile -v`.

### Task 2: Backend Selected-Language Contract

**Files:**
- Test: `tests/test_chat_language_selector_backend.py`
- Modify: `backend/copilot/schemas.py`
- Modify: `backend/copilot/router.py`
- Modify: `backend/copilot/service.py`
- Modify: `backend/copilot/session_context.py`
- Modify: `backend/copilot/audit.py`

**Interfaces:**
- Consumes: `selected_language: Literal["az", "en", "ru"] | None` from `ChatRequest`.
- Produces: `handle_chat(..., selected_language: str | None = None)`.
- Produces: session fields `selected_language`, `response_language`, `language_source`, `last_language_change_at`.
- Produces: audit fields `selected_language`, `response_language`, `language_source`, `model_name`, `model_profile`, `language_validation_passed`, `language_validation_fallback_used`.

- [x] Write failing API tests for valid `az`, `en`, `ru`, invalid language rejection, session persistence, and selected-language override.
- [x] Run `python -m unittest tests.test_chat_language_selector_backend -v` and confirm failures.
- [x] Add schema validation for `selected_language`.
- [x] Pass `payload.selected_language` through `/chat` and `/stream`.
- [x] Add service helpers to resolve selected language from UI, session, or fallback default.
- [x] Store selected-language fields in session context and audit.
- [x] Re-run backend selected-language tests.

### Task 3: Multilingual Deterministic Renderers and Validation

**Files:**
- Test: `tests/test_multilingual_response_language_lock.py`
- Modify: `backend/copilot/service.py`
- Modify: `backend/copilot/capability_registry.py`
- Modify: `backend/copilot/answer_validator.py`
- Modify: `backend/copilot/prompts.py`
- Modify: `backend/copilot/skill_renderers.py`

**Interfaces:**
- Consumes: response language `az|en|ru`.
- Produces: deterministic text for greeting, capability, clarification, complaint, severity count/list/compare, posture score, selected finding detail, risk/remediation.
- Produces: prompt language instructions for `az`, `en`, and `ru`.

- [x] Write failing tests for `az` selected + English count, `en` selected + Azerbaijani count, `ru` selected + mixed posture score, capability, complaint, and no translation-failure text.
- [x] Run `python -m unittest tests.test_multilingual_response_language_lock -v` and confirm failures.
- [x] Extend prompt language maps and prompt builders to `ru`.
- [x] Extend deterministic service renderers and capability registry to `ru`.
- [x] Extend selected-item templates and posture renderer to `ru`.
- [x] Add lightweight visible-language validation and safe fallback for `az|en|ru`.
- [x] Re-run multilingual lock tests.

### Task 4: Frontend Language Selector

**Files:**
- Test: `tests/test_frontend_language_selector.py`
- Modify: `frontend/index.html`
- Modify: `frontend/app.js`
- Modify: `frontend/styles.css`

**Interfaces:**
- Produces: selector with values `az`, `en`, `ru`.
- Produces: `localStorage["dspm_copilot_language"]`.
- Produces: every `/api/v1/copilot/chat` payload includes `selected_language`.

- [x] Write failing static frontend tests checking selector markup, options, localStorage key, and payload field.
- [x] Run `python -m unittest tests.test_frontend_language_selector -v` and confirm failures.
- [x] Add selector markup near Copilot header.
- [x] Add JS state helpers, storage persistence, change handler, and payload inclusion.
- [x] Add CSS matching existing compact Copilot UI.
- [x] Re-run frontend selector tests.

### Task 5: Docs, Static Searches, and Verification

**Files:**
- Create: `docs/gemma3n_e4b_language_selector_integration.md`
- Modify: any stale active docs/tests that assert `qwen3:1.7b`.

**Interfaces:**
- Produces: documentation of model profile, request schema, language selector behavior, Russian support scope, tests, and manual verification steps.

- [x] Write the integration doc.
- [x] Run targeted tests:
  - `python -m unittest tests.test_gemma3n_model_profile -v`
  - `python -m unittest tests.test_chat_language_selector_backend -v`
  - `python -m unittest tests.test_multilingual_response_language_lock -v`
  - `python -m unittest tests.test_frontend_language_selector -v`
- [x] Run important existing tests that exist locally, adapting names to actual files.
- [x] Run `python -m compileall backend/copilot`.
- [x] Run `python -m unittest discover tests`.
- [x] Run static searches for stale active qwen defaults, selected-language fields, and forbidden language-failure text.
- [x] Stage only relevant files.
- [x] Commit locally with `Integrate gemma3n model and chat language selector`.
- [x] Do not push.
