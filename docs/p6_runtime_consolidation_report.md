# P6 Runtime Consolidation — Report

Branch: `copilotv2` (main untouched, nothing pushed).
Companion analysis: `docs/p6_runtime_consolidation_analysis.md`.

## P5 verification result

Verified at source level and via tests — **all three P5 items are really
implemented** (commit `fc287dd`), nothing was missing:

- `backend/copilot/evidence_sensitivity.py` — centralized, context-aware
  EvidenceSensitive classifier; blocks provider-final for evidence-sensitive
  DSPM facts (counts, findings, severity, scan, risk score, breakdown,
  fact-asserting explanation questions); short follow-ups inherit
  sensitivity from previous task context.
- `backend/copilot/correction_detection.py` + `severity.py::mentioned_severities`
  — single-source correction/severity detectors; service, dispatcher,
  planner, intent_router delegate; language corrections delegate to
  `language_service`.
- `backend/copilot/correction_controller.py` — typed `CorrectionType` /
  `CorrectionDecision`, rejected-route capture, evidence re-check for
  factual corrections, rejected route not repeated (planner consults
  `last_failed_route`).

`tests/test_p5_core_runtime_fixes`: **26/26 OK** on this tree before any P6
change.

## Files changed

```
backend/copilot/task_types.py          NEW — typed TaskSpec registry (category,
                                       FinalAnswerPolicy, requires_evidence) for all
                                       planner TaskType literals + runtime answer types;
                                       legacy-prefix adapter for unknown dynamic names
backend/copilot/state_writer.py        NEW — canonical write API for conversational
                                       state (answer envelope, rejected route, correction
                                       effects, selected finding, shown items, count
                                       scope, language decision); every writer re-syncs
                                       conversation_state_v2
backend/copilot/routing_authority.py   NEW — single joint Situation/Route decision
                                       (classifier + dispatcher on identical inputs,
                                       classifier fields merged into dispatch metadata,
                                       owns TASK_FRAME_COMPATIBLE_ROUTES, documents the
                                       authority order incl. arbiter-as-tie-breaker-only)
backend/copilot/service.py             _controlled_verbalizer_runtime_block_reason uses
                                       task_types.verbalizer_block_reason instead of the
                                       inline prefix tuple + name set; _functional_tool_result
                                       and _render_functional_answer are table-driven;
                                       _normalize_conversation_state delegates to
                                       state_writer.sync; _meta_no_provider_response and
                                       _selected_finding_context_update write through
                                       state_writer; handle_chat consumes
                                       routing_authority.decide() instead of assembling
                                       classifier + dispatcher + task-frame set inline
tests/test_p6_runtime_consolidation.py NEW — 22 tests (see below)
docs/p6_runtime_consolidation_analysis.md  NEW
docs/p6_runtime_consolidation_report.md    NEW
```

## Typed TaskType / dispatch-table result

- `task_types.TASK_REGISTRY` is the single policy table: every planner
  `TaskType` literal (enforced by test) plus runtime-only answer types
  (`model_status`, `provider_unavailable`, `previous_answer`,
  `why_misunderstood_previous_request`, `cancel_current_topic`) has a typed
  `TaskSpec` (category, final-answer policy, evidence requirement).
- Controlled-verbalizer blocking now derives from typed metadata via
  `verbalizer_block_reason()`. Unknown dynamic names
  (`severity_count_subset` …) resolve through the documented legacy-prefix
  adapter to the protected policy; genuinely unknown names keep the historic
  permissive default. A parity test proves the typed policy is
  behavior-identical to the old string rule across all registry names, all
  prefix families, and unknown probes.
- `_functional_tool_result` and `_render_functional_answer` are now
  dispatch tables (`_FUNCTIONAL_SCAN_TOOLS`, `_FUNCTIONAL_ITEM_TOOLS`, local
  renderer map) instead of if/elif chains.
- Adapter approach, per scope: legacy string task_type values keep flowing
  through the runtime; the typed layer owns the *policy*. The ~30 remaining
  `task_type ==` handler-selection branches inside `handle_chat`'s execution
  flow were intentionally not rewritten (documented legacy path).

## State consolidation result

- `state_writer` is the canonical write path: it mutates the legacy session
  keys (kept as the serialization detail for backward compatibility) and
  re-syncs `conversation_state_v2` via the `ConversationState` round-trip so
  the typed view cannot drift from what was written.
- Converted write sites: `_meta_no_provider_response` (answer envelope,
  correction effects, clear-selected-finding — covers all five correction
  call sites since they pass `correction_state_effects` through it) and
  `_selected_finding_context_update` (selected finding + shown items, now
  ends with a canonical sync). `_normalize_conversation_state` delegates to
  `state_writer.sync`.
- Tests prove: canonical writes are visible in both the legacy keys and the
  typed view/v2 payload; rejected-route state persists through sync; the
  active TaskFrame survives sync; legacy raw-dict writers remain readable
  (old callers still work).

## Router consolidation result

- `routing_authority.decide()` is the one entry point for the joint
  deterministic Situation/Route decision: it runs `situation_classifier` and
  `route_dispatcher` on identical inputs, merges classifier fields into the
  dispatch decision metadata, and owns `TASK_FRAME_COMPATIBLE_ROUTES`.
  `service.handle_chat` consumes the `RoutingOutcome` instead of assembling
  the layers inline.
- Layer authority is now documented in the module docstring: dispatcher
  early routes (P0 > complaints > corrections > professional > contract) >
  TaskFrame resolution > contract routes / intent_router > structured
  planner > situation arbiter (tie-breaker only, never a primary fact
  source) > evidence gate.
- Duplicate detection was already single-sourced in P5
  (`correction_detection`, `severity`, `language_service`); the authority
  module closes the remaining inline duplication in `handle_chat`.
- Tests prove the consolidated outcome equals what the underlying layers
  return on identical inputs (no second conflicting decision) and that
  correction/language-complaint routes keep precedence over task frames.

## Tests added

`tests/test_p6_runtime_consolidation.py` — 22 tests:

- **TypedTaskRegistryTests** — registry covers every planner TaskType;
  typed policy is behavior-identical to the legacy string rule (parity
  oracle); resolution source tags; evidence flag from typed metadata.
- **RuntimeVerbalizerGateTests** — the service gate still blocks protected
  tasks by name, dynamic prefixed names, `general` (provider-final
  required), and evidence-bearing metadata; social tasks stay eligible.
- **CanonicalStateWriterTests** — answer-envelope write/read consistency;
  legacy `or`-preserve semantics of `last_answer_type`; rejected-route
  persistence through sync into the typed view; selected finding + shown
  items round-trip; clear-selected-finding; legacy raw-dict writers still
  readable; TaskFrame survives canonical sync.
- **RoutingAuthorityTests** — consolidated outcome equals direct
  classifier/dispatcher results; classifier fields merged into dispatch
  metadata; plain DSPM question takes no early route and stays
  task-frame-compatible; wrong-route and language-complaint routes are not
  task-frame-compatible; audit metadata identical to dispatcher metadata.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_p5_core_runtime_fixes
python -m unittest tests.test_p6_runtime_consolidation -v
python -m unittest tests.test_p5_core_runtime_fixes tests.test_root_quality_invariants tests.test_english_first_real_ui_regression
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_limit_parser_intent_router \
    tests.test_ai_planner_structured_decision tests.test_ai_planner_validation \
    tests.test_ai_planner_routing_preserves_fast_paths tests.test_random_next_unshown_selection \
    tests.test_session_selection_memory tests.test_followup_another_one \
    tests.test_conversation_critical_failures tests.test_conversation_failure_repro \
    tests.test_language_final_fixes
python -m unittest discover tests
```

## Test results

- New P6 suite: **22/22 OK**.
- P5 + root-quality + English-first bundle: **53 tests OK**.
- Classic Copilot regression bundle (120 tests): first run had 1 failure —
  `test_conversation_critical_failures.test_together_request_returns_3_items`
  — the exact flake documented in the P5 report (cross-run session-store
  leakage; session contexts persist to disk between runs). The module passes
  33/33 in isolation and the full bundle passed **120/120 OK** on immediate
  re-run with no code change. Not a regression.
- Full discovery: `python -m unittest discover tests` —
  **Ran 1022 tests in 305.820s — OK** (exit code 0). The failures reported
  at the P5 baseline (Cyrillic language expectation, PDF-artifact transcript
  order-dependence) did not reproduce on this run.

## Remaining legacy paths / risks

- ~30 `task_type ==` handler-selection branches remain inside
  `handle_chat`'s execution flow; the typed layer owns policy, not handler
  selection. Migrating handler selection to the registry is a future step.
- Most raw session-dict writes outside the converted sites still bypass
  `state_writer`; they remain readable by the typed view, and the three
  normalize points re-sync, but a full write-path migration is future work.
- `intent_router` contract routes and planner heuristics still run after the
  routing authority (documented order); they were not merged into it.
- `small_talk` / `capability_help` remain exempt from the evidence gate
  (P5-documented, contract-tested); closing fully still belongs to a later
  router pass.
- Live-Ollama behavior not re-verified end-to-end (tests mock the provider).

No push was performed; `main` was not touched.
