# Targeted Runtime Code-Debt Report — DSPM AI Copilot

Date: 2026-07-08 · Branch: `copilotv2` · **Analysis only — nothing changed.**
Companion: `docs/targeted_runtime_architecture_analysis.md`.

Each item lists concrete locations, **severity** (critical/high/medium/low),
**risk** (correctness/hallucination/language/maintainability/UX/performance),
**action** (keep/consolidate/rewrite/delete/move-to-fallback-only/move-to-typed-frame),
and **confidence**.

---

## 1. Duplicated logic (the largest pile)

### 1.1 Complaint / correction / meta detection — 5–6 parallel copies
Same intent detected with divergent phrase lists in:
- `route_dispatcher.detect_wrong_route_complaint / detect_why_previous_answer / detect_count_conflict_explanation`
- `service._detect_complaint_about_wrong_route / _detect_why_previous_answer / _detect_count_conflict_explanation` (service.py:859–891)
- `planner._is_wrong_route_complaint / _is_why_previous_answer_question / _is_count_conflict_question` (planner.py:712–758)
- `situation_classifier._add_complaints` (situation_classifier.py:354)
- `situation_guardrails._is_wrong_route_recovery / _is_conversation_tracking_complaint`
- `task_frame_controller._is_correction`; `conversation_repair.detect_*`

severity: **critical** · risk: correctness + maintainability · action: **consolidate** into one `CorrectionController` + one detector table · confidence: high

### 1.2 Severity detection — 4 copies
`severity.severity_from_text` / `is_severity_breakdown_request` / `bare_severity_followup`; `situation_classifier._severity_terms`; `intent_router._mentioned_severities`; `planner._mentioned_severities`. Divergent alias/regex sets (e.g. `_fold` folds diacritics, others don't).

severity: **high** · risk: correctness · action: **consolidate** into `severity.py` as the single source · confidence: high

### 1.3 Language detection — 5 surfaces
`language_runtime.decide_language` (authoritative), `language_service.resolve_language`, `language_detector`, `intent_router._response_language`, `situation_classifier._fold` diacritic folding, `task_frame_controller._fold`. Only `decide_language` should decide; the others re-derive language locally.

severity: **high** · risk: language + correctness · action: **consolidate** to `language_runtime`; downgrade others to folding-only helpers · confidence: high

### 1.4 Evidence-sensitivity — 4 surfaces
`severity.is_severity_breakdown_request` + `bare_severity_followup`, `intent_router._is_severity_distribution_question`, `planner` evidence flags, `service._is_evidence_sensitive_question`. No single gate; see architecture report section A/H.

severity: **critical** · risk: hallucination · action: **rewrite** as one first-class `EvidenceSensitive` classifier · confidence: high

### 1.5 Fallback / canned meta answers — hardcoded template dicts
`service._LANGUAGE_COMPLAINT_ANSWERS`, `_PREV_ANSWER_CANNOT_RECREATE`, `_NO_PREV_ANSWER`, `_render_why_previous_answer`, `_render_wrong_route_complaint`, `_render_count_conflict_explanation`; overlapping with `conversation_repair` and `language_service.localized_language_complaint_answer`. Identical every turn and blocked from the verbalizer.

severity: **medium** · risk: UX · action: **move to fallback-only** (verbalize fact-free versions) · confidence: high

---

## 2. Dead code / dead literals

### 2.1 Dead mojibake literals in `planner.py`
36 corrupted-encoding literals in heuristic term lists (e.g. `"geniÅŸ mÉ™lumat"`, `"mÃ¼qayisÉ™"`, `"pillÉ™ pillÉ™"`). Their clean-UTF-8 duplicates carry the behavior; the mojibake variants can never match real normalized input.

severity: **medium** · risk: maintainability (misleads readers; hides that AZ matching relies on the clean copies) · action: **delete** the corrupted variants · confidence: high

### 2.2 Dead mojibake fold substitutions in `situation_classifier._fold`
Lines mapping `é™→e`, `ä±→i`, `äŸ→g`, `ã¶→o`, `åŸ→s`, `ã§→c`, `ã¼→u` (situation_classifier.py:290). `normalize_for_intent` already yields clean text upstream, so these never fire.

severity: **low** · risk: maintainability · action: **delete** · confidence: medium (verify no raw-bytes path reaches `_fold`)

### 2.3 Unused local in `route_dispatcher`
`raw = (message or "").lower()` computed then unused in `detect_previous_answer_rerender` (route_dispatcher.py:135). Minor.

severity: **low** · risk: maintainability · action: **delete** · confidence: high

---

## 3. Stringly-typed route/task risks

### 3.1 `planner.RoutePlan.task_type` string union + `if task_type == "…"` ladders
`TaskType = Literal[...]` drives ~15 long `if plan.task_type == "…"` branches in `service._handle_chat_impl`, and the same strings are re-tested by prefix in `_controlled_verbalizer_runtime_block_reason` (service.py:3265 `protected_task_prefixes`). A renamed/added task silently misses a branch or a block-prefix.

severity: **high** · risk: correctness · action: **move to typed frame** — enum `TaskType` + a dispatch table; derive the verbalizer block from the typed `BrainmapFamily`, not string prefixes · confidence: high

### 3.2 `situation_id` free-form strings
`situation_classifier` emits dotted string ids (`"dspm.count.severity_subset"`, `"workflow.aggregate_remediation"`) matched by string in `choose_situation_candidate` preference lists and `situation_policy`. Typo-fragile.

severity: **medium** · risk: correctness · action: **consolidate** into an enum/registry validated at import · confidence: medium

---

## 4. Overlapping modules

### 4.1 Six routing/classification layers
`intent_router`, `planner` (heuristic + LLM), `route_dispatcher`, `situation_classifier`, `fast_situation_arbiter`, `situation_arbiter` — all build candidate/route/plan objects from the same message. See architecture report section E.

severity: **critical** · risk: maintainability + correctness · action: **consolidate** to one SituationClassifier + LLM tie-break arbiter · confidence: high (design), medium (effort)

### 4.2 Triple state representation
`session_context` dict ⟷ `conversation_state.ConversationState` (typed adapter) ⟷ `task_frame_controller.TaskFrame` (persisted twice: `active_task_frame` and `conversation_state_v2.active_task_frame`) ⟷ per-turn `metadata`.

severity: **high** · risk: correctness + maintainability · action: **consolidate** onto the typed `ConversationState`+`TaskFrame` as the single write path; keep the dict as a serialization detail · confidence: high

### 4.3 `service.py` god module — 6074 LOC
Routing, rendering, evidence, state merge, audit, language, workflow, artifacts all in one file. ~120 module-level functions.

severity: **high** · risk: maintainability · action: **rewrite/split** by concern (routing / renderers / evidence / state / meta-recovery) — *after* the classifier/state consolidation, not before · confidence: high

### 4.4 `conversation_repair.py` vs `route_dispatcher` vs `situation_classifier`
Three modules independently detect repair/complaint/artifact/severity-subset situations.

severity: **medium** · risk: maintainability · action: **consolidate** repair detection into the single classifier · confidence: medium

---

## 5. Obsolete manual / Azerbaijani-priority paths

### 5.1 Azerbaijani-phrase-dominated follow-up + situation matching
`task_frame_controller._is_short_continuation / _is_detail_request / _is_correction / _belongs_to_other_route` and most `situation_classifier._add_*` lists are ASCII-Azerbaijani-first with sparse English. Contradicts the English-first product contract at the follow-up layer.

severity: **high** · risk: language + UX · action: **rewrite** as language-neutral intent signals (normalize both languages to shared concept tokens) · confidence: high

### 5.2 Default-language `"az"` defaults in typed contexts
`RouteDispatchContext.target_language = "az"` default; `TaskFrame` AZ-first object aliases; several renderers branch `if language == "az"` first. Harmless while `decide_language` is English-first, but re-encodes AZ-as-default at rest.

severity: **low** · risk: language · action: **consolidate** — default to `"en"` in typed defaults · confidence: medium

---

## 6. Metadata fields that duplicate each other

- Language: `selected_language`, `selected_language_source`, `target_language`,
  `response_language`, `last_answer_language`, `language_preference_locked`,
  `brainmap_language`, `brainmap_response_language` — 8 fields for one concept.
- Verbalizer: `fast_verbalizer_*` (~12 keys) and `controlled_verbalizer_*`
  (~18 keys) audited in parallel (`service.py` audit allow-list ~350–371).
- Scope: `last_count_scope_severities` vs `active_task_frame.scope_values` vs
  `last_requested_severity` — three scope stores.

severity: **medium** · risk: maintainability · action: **consolidate** onto the typed Situation/TaskFrame; keep a thin audit projection · confidence: medium

---

## 7. Tests that may hide regressions

- **Golden harness under-populated** relative to known failure classes (no
  explanation-style evidence questions, generic English follow-ups, or
  non-severity corrections). *Gap, not wrong.*
- **Golden + root-quality tests call `handle_chat` directly**, bypassing the
  FastAPI router / `selected_language_source` serialization — only
  `test_english_first_real_ui_regression` + `test_chat_language_selector_backend`
  cover the HTTP boundary. A router-level regression could pass service tests.
- **Exact-string assertions** in some older suites (capability/greeting) can
  ossify canned wording and would break if the verbalizer is (correctly) allowed
  to vary fact-free answers — update these to invariant assertions before that
  change.
- Any suite asserting the *current* AZ-first template meta answers word-for-word
  would resist the verbalizer-for-meta improvement.

severity: **medium** · risk: correctness (false confidence) · action: **consolidate** on the golden harness with audit-invariant assertions; add the three missing classes · confidence: high

---

## Risk-ranked action table

| # | Item | Severity | Risk | Action | Confidence |
|---|---|---|---|---|---|
| 1.4 | Evidence-sensitivity scattered / quantity-keyed | critical | hallucination | rewrite as first-class classifier | high |
| 1.1 | Complaint/correction detection ×6 | critical | correctness/maint | consolidate → CorrectionController | high |
| 4.1 | Six routing layers | critical | maint/correctness | consolidate → one classifier + arbiter | high |
| 3.1 | Stringly-typed TaskType ladders + block prefixes | high | correctness | enum + dispatch table | high |
| 4.2 | Triple state representation | high | correctness/maint | consolidate onto typed state | high |
| 1.2 | Severity detection ×4 | high | correctness | consolidate into severity.py | high |
| 1.3 | Language detection ×5 | high | language | consolidate to language_runtime | high |
| 5.1 | AZ-phrase-dominated follow-up/situation | high | language/UX | rewrite language-neutral | high |
| 4.3 | service.py 6074-LOC god module | high | maint | split (after 4.1/4.2) | high |
| 1.5 | Hardcoded meta/correction templates | medium | UX | verbalize fact-free versions | high |
| 2.1 | 36 dead mojibake literals in planner | medium | maint | delete | high |
| 3.2 | Free-form situation_id strings | medium | correctness | enum/registry | medium |
| 4.4 | conversation_repair overlap | medium | maint | consolidate | medium |
| 6 | Duplicate metadata fields | medium | maint | consolidate + audit projection | medium |
| 7 | Test gaps / handle_chat-only replay | medium | correctness | extend golden harness | high |
| 2.2 | Dead mojibake fold subs | low | maint | delete | medium |
| 2.3 | Unused local in route_dispatcher | low | maint | delete | high |
| 5.2 | AZ default in typed contexts | low | language | default to en | medium |

## Recommended cleanup order

1. **EvidenceSensitive classifier (1.4)** — biggest hallucination reducer;
   isolatable; makes the provider gate uniform. Do first.
2. **Consolidate detectors (1.1, 1.2, 1.3)** into single-source helpers, keeping
   behavior identical (pure refactor, test-backed). Enables everything else.
3. **CorrectionController (1.1 handling)** on top of the consolidated detectors +
   typed previous-answer state; add `rejected_route` memory.
4. **Typed TaskType + dispatch table (3.1)** and derive the verbalizer block from
   `BrainmapFamily` instead of string prefixes.
5. **State consolidation (4.2)** onto `ConversationState`/`TaskFrame`.
6. **Router consolidation (4.1)** — fold intent_router/planner-heuristic/
   fast_arbiter candidate-building into the one SituationClassifier.
7. **Verbalizer-for-fact-free-meta (1.5)** once CorrectionController + typed
   families exist.
8. **Split service.py (4.3)**; delete dead literals (2.1/2.2/2.3) opportunistically.
9. **Extend golden harness (7)** in lockstep with each step above.

## What NOT to change yet

- **Do not touch the evidence hard-block in
  `_controlled_verbalizer_runtime_block_reason` for DSPM/structured families** —
  it is the primary anti-hallucination guarantee. Only *narrow* it to fact-free
  meta answers, and only after CorrectionController + typed families exist.
- **Do not delete the deterministic renderers** — they must remain the source of
  DSPM facts; the verbalizer only re-words fact-free text.
- **Do not remove the six-layer routing before the consolidated classifier is
  test-proven** against the golden harness — the layers currently encode real,
  tested behavior; collapse them behind green invariants, not ahead of them.
- **Do not "fix" AZ-first phrase lists by adding more English phrases** — that
  deepens the drift; replace with language-neutral concept tokens instead.
- **Do not rewrite `service.py` first** — split it only after state/router
  consolidation, or the split will just relocate the coupling.
