# P5 Core Runtime Fix — Report

Branch: `copilotv2` (main untouched, nothing pushed).
Companion analysis: `docs/p5_core_runtime_fix_analysis.md`.

## Scope delivered

1. **EvidenceSensitive classifier** — first-class, centralized, context-aware.
2. **Correction / severity / language detector consolidation** — single-source.
3. **CorrectionController** — typed corrections + rejected-route memory.

## Files changed

```
backend/copilot/evidence_sensitivity.py   NEW — EvidenceDecision + classify_evidence_sensitivity():
                                          noun+quantity (behavior-preserving), fact-assertion
                                          patterns, contextual short-follow-up inheritance,
                                          definitional exemption
backend/copilot/correction_detection.py   NEW — single source for wrong-route / count-conflict /
                                          why-previous detection (union of the three drifted copies)
backend/copilot/correction_controller.py  NEW — CorrectionType enum, CorrectionDecision,
                                          resolve_correction(), correction_state_effects(),
                                          severity_correction_requested(), directive-aware
                                          requested-language resolution
backend/copilot/severity.py               mentioned_severities() + SEVERITY_MENTION_PATTERNS —
                                          the only severity-mention spec table
backend/copilot/service.py                detectors delegate to correction_detection;
                                          _severity_correction_requested delegates to controller;
                                          _is_evidence_sensitive_question delegates to classifier;
                                          evidence gate now runs the classifier (with session
                                          state) for every plan reaching the provider-final branch
                                          (small_talk / capability_help exempt);
                                          _meta_no_provider_response gained extra_state /
                                          clear_selected_finding; all five correction call sites
                                          record last_failed_route + last_user_correction and
                                          wrong-route corrections drop current_item
backend/copilot/route_dispatcher.py       three detectors delegate to correction_detection
                                          (gains the previously missing "incorrect" family)
backend/copilot/planner.py                three detectors delegate; _mentioned_severities
                                          delegates to severity.py; rejected-route consult:
                                          ambiguous details follow-up after a rejected
                                          selected-finding route → clarification
backend/copilot/intent_router.py          _mentioned_severities delegates to severity.py
tests/test_p5_core_runtime_fixes.py       NEW — 26 tests (see below)
docs/p5_core_runtime_fix_analysis.md      NEW
docs/p5_core_runtime_fix_report.md        NEW
```

Not committed (pre-existing, unrelated working-tree edits): `backend/copilot/audit.py`,
`tests/test_provider_health_circuit_breaker.py`, `tests/test_skill_workflow.py`,
and the `Claude/` folder deletions.

## How the three scoped problems were fixed

### 1. EvidenceSensitive classifier

`evidence_sensitivity.classify_evidence_sensitivity(message, session_state)`
returns a typed `EvidenceDecision` and is the single evidence gate in front of
the free provider-final call. It now catches, in addition to the old
noun+quantity class:

- fact assertions: "why is this high?", "is this critical?", "why did it
  classify this as medium?", "how risky is our environment", "security
  posture rundown" — with a negative lookahead so "high security standards"
  style adjective uses remain answerable;
- context-inherited follow-ups: "and the rest?", "why?" (≤6 words with a
  continuation cue) when session context proves the previous answer was a
  count/list/distribution.

The gate no longer requires `task_type == "general"`: every plan reaching the
provider-final branch is classified (contract-tested `small_talk` /
`capability_help` exempt). Blocked turns return the deterministic
clarification with `evidence_topic`/`evidence_reason` audit fields, zero
provider calls.

### 2. Detector consolidation

- Wrong-route / count-conflict / why-previous phrase families live only in
  `correction_detection.py`; service, dispatcher, and planner delegate. The
  dispatcher gained the "that is incorrect" family it had drifted away from,
  so wrong-numbers complaints now match at the dispatch layer too (same
  handler, earlier and consistently).
- The severity-mention spec table lives only in `severity.py`
  (`mentioned_severities`); intent_router and planner delegate (byte-identical
  behavior — the two copies were already identical).
- Language: complaint detection and requested-language parsing were already
  single-sourced in `language_service`; the controller adds directive-aware
  resolution ("why are you writing in azerbaijani? **answer in english**" →
  `en`, not `az`).

### 3. CorrectionController

`correction_controller.resolve_correction(message, session_state)` returns a
typed `CorrectionDecision`:

- `CorrectionType`: `count_conflict`, `wrong_fact`, `wrong_route`,
  `meta_why`, `wrong_language`.
- `rejected_route` is captured from `last_task_type`/`last_answer_type`.
- `wrong_fact` (correction quoting severities/numbers) sets
  `needs_evidence_recheck` — the existing evidence-backed breakdown
  correction path still renders the real counts.
- Every correction turn persists `last_failed_route` + `last_user_correction`
  (previously written by exactly one hardcoded site and consulted by nothing).
- Wrong-route corrections clear the selected finding, and the planner now
  consults the rejected-route memory: an ambiguous "give me details" after a
  rejected selected-finding route yields a clarification instead of re-running
  the rejected route. Explicit references ("explain this finding") still work.

## Tests added

`tests/test_p5_core_runtime_fixes.py` — 26 tests:

- **EvidenceSensitiveClassifierTests** — quantity, definitional/social
  exemptions, fact assertions, generic-adjective exemptions, contextual
  short follow-ups (with and without context).
- **EvidenceGateRuntimeTests** — poisoned-provider proof: the mocked provider
  *returns* invented numbers ("High: 4713…") and the tests assert those
  numbers never reach a final answer for fact-assertion questions,
  contextual follow-ups, or quantity questions (real counts shown instead).
- **DetectorConsolidationTests** — an agreement matrix asserting service,
  dispatcher, and planner surfaces return identical detection results for the
  same messages (the consolidation invariant), plus the dispatcher
  "incorrect"-family catch-up and single-source severity mentions.
- **CorrectionControllerTests** — typed resolution, rejected-route capture,
  evidence-recheck flag, requested-language resolution, state effects.
- **RejectedRouteNotRepeatedTests** — planner-level: ambiguous details after
  a rejected selected route → clarification; without rejection → unchanged;
  explicit reference overrides rejection.
- **CorrectionRuntimeRegressionTests** — real-transcript regression with the
  poisoned provider: wrong-breakdown complaint → evidence-backed correction,
  wrong numbers never repeated; "why u give medium alerts lists?" → meta, no
  list; language correction stays English.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_p5_core_runtime_fixes -v
python -m unittest tests.test_root_quality_invariants tests.test_greeting_status_simple_fast_paths \
    tests.test_limit_parser_intent_router tests.test_ai_planner_structured_decision \
    tests.test_ai_planner_validation tests.test_ai_planner_routing_preserves_fast_paths \
    tests.test_random_next_unshown_selection tests.test_session_selection_memory \
    tests.test_followup_another_one tests.test_conversation_critical_failures \
    tests.test_conversation_failure_repro tests.test_language_final_fixes
python -m unittest discover tests
```

## Test results

- New P5 suite: **26/26 OK**.
- Targeted regression bundle: 138 tests, **1 failure —
  `test_language_final_fixes.test_cyrillic_and_mojibake_russian_get_unsupported_fast_response`
  — verified pre-existing**: it fails identically with all P5 changes
  stashed (stale `language == "az"` expectation from before the
  English-first passes). Not introduced and not fixed here (out of scope).
- One flaky observation: `test_conversation_critical_failures.test_together_request_returns_3_items`
  failed once in an early bundle run, then passed in isolation, in the same
  bundle re-run, and at baseline — cross-run session-store leakage (session
  contexts persist to disk between runs), not a code regression.
- Full discovery: `python -m unittest discover tests` —
  **Ran 1000 tests in 311.028s — FAILED (failures=3)**, all three verified
  not caused by this pass:
  1. `test_language_final_fixes.test_cyrillic_and_mojibake_russian_get_unsupported_fast_response`
     — **pre-existing**: fails identically with all P5 changes stashed
     (stale `az` expectation vs the English-first contract).
  2. `test_golden_real_conversations.test_pdf_artifact_link_ux_transcript`
     (two assertions in one test) — **order-dependent flake**: passes in
     isolation on this build; the failure is a capability-answer variant
     capitalization ("Tapıntı" vs expected "tapıntı") from the persisted
     anti-repetition variant rotation, which this pass does not touch.

```
Ran 1000 tests in 311.028s
FAILED (failures=3)   # 1 pre-existing, 1 flaky test (2 assertions), none from P5
New P5 suite alone: Ran 26 tests — OK
```

## Remaining risks / deferred

- `small_talk` / `capability_help` plans are exempt from the evidence gate to
  keep capability questions ("can you count alerts?") answerable; a factual
  question misclassified as small talk could theoretically still reach
  provider-final. Mitigated by contract routes catching these earlier;
  closing it fully belongs to the router consolidation (cleanup step 6).
- The rejected-route consult covers the selected-finding detail family (the
  observed bug class). Other route families still rely on correction routes
  running before them structurally.
- The pre-existing `test_language_final_fixes` Cyrillic expectation should be
  reconciled with the English-first contract in a dedicated pass.
- Live-Ollama behavior not re-verified end-to-end (tests mock the provider;
  the poisoned-provider tests are the stricter grounding proof).

No push was performed; `main` was not touched.
