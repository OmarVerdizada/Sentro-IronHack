# P6 Runtime Consolidation — Analysis

Branch: `copilotv2`. Companion report: `docs/p6_runtime_consolidation_report.md`.

## Phase 1 — P5 verification result

All three P5 deliverables are **really implemented at source level** (commit
`fc287dd`), not just reported:

1. **EvidenceSensitive classifier** — `backend/copilot/evidence_sensitivity.py`
   exists with `EvidenceDecision` + `classify_evidence_sensitivity()`:
   centralized, context-aware (short follow-ups inherit sensitivity from
   `last_answer_type`/count-scope/`active_task_frame` session context),
   covers noun+quantity, fact-assertion patterns (severity/posture/riskiness
   assertions), with definitional exemption. `service.py` runs it in the
   evidence gate in front of the provider-final branch.
2. **Detector consolidation** — `backend/copilot/correction_detection.py` is
   the single source for wrong-route / count-conflict / why-previous
   detection; `service.py`, `route_dispatcher.py`, and `planner.py` delegate.
   Severity mentions live only in `severity.py::mentioned_severities`.
   Language complaint/request parsing delegates to `language_service`.
3. **CorrectionController** — `backend/copilot/correction_controller.py` with
   typed `CorrectionType` (`count_conflict`, `wrong_fact`, `wrong_route`,
   `meta_why`, `wrong_language`), `CorrectionDecision` capturing
   `rejected_route` from session state, `needs_evidence_recheck` for factual
   corrections, `clear_selected_finding` for wrong-route, and
   `correction_state_effects()` persisting `last_failed_route` +
   `last_user_correction` (consulted by the planner so rejected routes are
   not repeated).

Verification: `tests/test_p5_core_runtime_fixes` — 26/26 OK on this tree.
Nothing was missing; no P5 completion work was needed.

## Phase 2 — problems addressed

### Step 4 — stringly-typed task dispatch

`RoutePlan.task_type` is a `Literal[...]` of ~40 strings; the controlled
verbalizer's blocking policy was a 14-entry string-prefix tuple plus an
11-entry name set inline in `service.py`. A new task name missing both fell
silently into the most permissive policy (verbalizer allowed).
`_functional_tool_result` / `_render_functional_answer` were if/elif chains.

### Step 5 — duplicated conversational state

The session dict, `ConversationState`, `conversation_state_v2`, TaskFrame
payloads, and per-handler raw-key writes duplicated state. Only 3 call sites
re-synced the typed view (`_normalize_conversation_state`); most handlers
mutated raw keys directly, so the typed view could drift until the next
normalize.

### Step 6 — overlapping routing layers

`service.handle_chat` assembled `situation_classifier` +
`route_dispatcher` inline, merged classifier fields into dispatch metadata
inline, and kept the task-frame-compatible route set inline. Layer authority
existed in behavior but was documented nowhere and owned by no module.

## Design chosen (adapter-first, behavior-preserving)

- **`task_types.py`** — typed `TaskSpec` registry (category, final-answer
  policy, evidence requirement) for every planner `TaskType` literal plus
  runtime-only answer types. Unknown names fall back to the documented
  legacy-prefix adapter (protected/structured), then to the historic
  permissive default. A parity test proves the typed policy is
  behavior-identical to the old string rule for all registry names, all
  prefix families, and unknown probes.
- **`state_writer.py`** — canonical write API (answer envelope, rejected
  route, correction effects, selected finding, shown items, count scope,
  language decision) that mutates legacy keys and re-syncs
  `conversation_state_v2` in one place. Legacy raw-dict writes remain
  readable — `ConversationState.from_legacy_context` derives from legacy
  keys — so old callers keep working.
- **`routing_authority.py`** — single `decide()` running classifier +
  dispatcher on identical inputs, merging classifier fields into the
  dispatch decision, owning `TASK_FRAME_COMPATIBLE_ROUTES`, and documenting
  the authority order (dispatcher early routes > task frames > contract
  routes > planner > arbiter-as-tie-breaker > evidence gate).

Deliberately **not** done (risk control): no rewrite of the ~30 remaining
`task_type ==` comparisons that select handlers inside `handle_chat`'s
execution flow; no migration of every raw session-dict write; no deletion of
`intent_router`/`situation_arbiter` logic. These are documented as remaining
legacy paths in the report.
