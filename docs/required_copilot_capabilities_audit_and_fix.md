# DSPM Copilot Capability Audit and Fix

Date: 2026-07-01
Branch: copilotv2
Scope: local `DSPM_Project-main - owl` worktree only

## Active Runtime

- Backend runtime: FastAPI in `backend/app.py`.
- Active Copilot API: `backend/copilot/router.py`, `/api/v1/copilot/chat`.
- Main orchestration: `backend/copilot/service.py`.
- Frontend runtime: static `frontend/` files, with Copilot chat posted from `frontend/app.js`.
- Local LLM provider: Ollama through `backend/copilot/llm_client.py`.
- Inactive backup folder: `backend/copilot_backup_before_ai_understanding_fix`.

## Lifecycle Audited

1. Authenticated principal is supplied by the backend router.
2. `service.py` validates input and loads session context.
3. `intent_router.py` deterministically routes greetings, capability, complaints, counts, lists, compare, remediation, report/export, and clarification follow-ups.
4. Non-DSPM routes skip retrieval and provider calls.
5. `structured_queries.py` handles count/list/compare over existing scan data without LLM counting or sorting.
6. Ollama remains available for bounded narrative paths only.
7. `answer_validator.py` validates language boilerplate, count/list mismatch, random evidence, and sensitive values.
8. `masking.py` and `guardrails.py` mask sensitive values and remove debug/footer/local-path noise.
9. Session context is updated through existing `session_context.py`.
10. Audit events are written through existing Copilot audit logging with provider/tool metadata.

## Fix Summary

| Area | Finding | Fix |
| ---- | ------- | --- |
| Intent routing | Small talk, capability, complaint, count/list, and follow-up could fall into provider/planner routes. | Added deterministic `IntentRoute` contract and integrated it before planner/tool/RAG paths. |
| Language | Uppercase English `I` was treated as an Azerbaijani signal. | Removed plain `I` from Azerbaijani character detection. |
| Language lock | Explicit language preference was not applied to the deterministic route. | Router now honors `language_preference_locked` until an explicit switch is requested. |
| Counts | Count answers could be exposed through narrative paths. | `count_findings` returns only structured counts, no item names. |
| Lists | Critical alert requests needed finding/file terminology and latest-scan context. | Deterministic list answers include latest scan, total critical findings/files, bounded items, and no fake alert objects. |
| Remediation compound | "critical alerts and what should I do" could lose per-item remediation intent. | Compound list-plus-remediation requests now produce bounded deterministic item recommendations. |
| Scan comparison | Compare output lost scan IDs and critical delta counts. | Structured comparison now returns scan IDs and critical delta metadata. |
| Capability answers | Capability text could be improvised by the model. | Added `capability_registry.py` for supported/unsupported local capabilities. |
| Validation | Wrong-language boilerplate and unmasked secrets needed a single contract check. | Added `answer_validator.py` and stronger shared masking helpers. |
| Translation fallback | Bad translation fallback could surface failure wording. | Safe Azerbaijani fallback avoids "translation failed" or "cannot answer in Azerbaijani" phrasing. |

## Tests Added or Updated

- `tests/test_required_copilot_capabilities.py`
- `tests/test_full_copilot_capability_regression.py`
- `tests/test_copilot_contract_layer.py`
- `tests/test_copilot_contract_integration.py`
- Existing language/service/MVP regressions updated for current-message language plus explicit language locks.

## Verification Commands

- `python -m py_compile backend/copilot/intent_router.py backend/copilot/structured_queries.py backend/copilot/answer_validator.py backend/copilot/capability_registry.py backend/copilot/masking.py backend/copilot/service.py backend/copilot/guardrails.py backend/copilot/translator.py`
- `python -m unittest tests.test_required_copilot_capabilities tests.test_full_copilot_capability_regression -v`
- `python -m unittest discover tests`
- Static searches for debug footer text, `<think>`, wrong-language boilerplate, and local path leakage.

## Remaining TODOs

- Real PDF/export artifact generation is still intentionally bounded by the existing backend artifact implementation.
- Broader natural-language explanations still depend on the local Ollama model quality when deterministic templates are not enough.
- Frontend polish was not changed in this pass because the active failures were backend contract issues.

## No Push

No remote push is part of this task.
