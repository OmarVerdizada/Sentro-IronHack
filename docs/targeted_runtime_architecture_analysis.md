# Targeted Runtime Architecture Analysis — DSPM AI Copilot

Date: 2026-07-08 · Branch: `copilotv2` · **Analysis only — no runtime source, tests, or config changed.**

## Executive summary

The Copilot runtime is **deterministic-first and safe against most hallucination**,
but its intelligence is spread across **six parallel classification/routing
layers** and **three parallel state representations**, with the same
complaint/correction/severity/language detection re-implemented in 4–6 places.
The result matches the reported symptoms:

- **Evidence safety** is now mostly enforced, but by a *single helper*
  (`service._is_evidence_sensitive_question`) bolted in front of one provider
  call — not a first-class gate. Explanation-style evidence questions
  ("why is this high?", "why did it classify this as medium?") can still slip
  toward provider-final because the helper keys on *quantity* words, not the
  fact that the answer would assert a DSPM fact.
- **Contextual follow-ups** work for the cases that were explicitly patched
  (`low?`, `and high?`, `başqa biri`) but through **two disconnected systems**
  (the typed `TaskFrame` controller, which is Azerbaijani-phrase-dominated, and
  the severity helpers added later in `intent_router`/`planner`). Generic
  follow-ups ("why?", "that one?", "what about it?") are not resolved.
- **Correction recovery is not a controller** — it is ~6 scattered detector
  functions plus hardcoded template answers that are **deliberately blocked from
  the verbalizer**, which is why corrections read robotic and occasionally
  repeat a route.
- **The controlled verbalizer is reachable only for social/capability/
  educational** families; every evidence, structured, meta, scan, and artifact
  route is force-blocked. That block is correct for evidence answers but is the
  main reason the product "feels scripted" on meta/correction turns that carry
  no DSPM facts.

The durable direction is **collapse the six routers into one typed
Situation→TaskFrame decision, make EvidenceSensitivity and Correction
first-class typed policies, and let the verbalizer re-word fact-free answers**
while keeping the hard evidence block. This removes whole classes of the
recurring bugs instead of adding more phrase patches.

## Reports read

Read as context (not proof), verified against source:

- `docs/dspm_ai_copilot_overall_report_en.md` — product vision & layer model.
- `docs/dspm_copilot_root_quality_analysis.md` / `_fix_report.md` — the most
  recent root-cause pass (this branch, commit `b8fb169`): language-aware polish
  fallbacks, evidence guard, breakdown/bare-severity routing, correction
  detectors, mojibake guard.
- `docs/model_upgrade_benchmark_report.md` / `_implementation_report.md`
  (commit `78f77c0`) — model is deterministic-first; routing is model-independent.
- `docs/english_first_real_ui_regression_*`, `docs/english_first_ai_reachability_*`,
  `docs/language_runtime_general_report.md` (absent — noted),
  `docs/language_runtime_analyze_fix_report.md` — language runtime history.
- `docs/p4a_response_brainmap_contract_report.md`,
  `docs/p4b_controlled_natural_verbalizer_3s_fallback_report.md`,
  `docs/p4ab_structured_followup_regression_fix_report.md` — brainmap/verbalizer.

Missing: `docs/language_runtime_general_report.md` does not exist (the general
language report is `docs/language_runtime_analyze_fix_report.md`).

## Source areas inspected

`service.py` (6074 LOC), `planner.py` (1451), `intent_router.py`,
`route_dispatcher.py`, `situation_classifier.py`, `situation_arbiter.py`,
`fast_situation_arbiter.py`, `situation_policy.py`, `situation_guardrails.py`,
`response_brainmap.py`, `controlled_verbalizer.py`, `verbalizer.py`,
`conversation_state.py`, `session_context.py`, `task_frame_controller.py`,
`conversation_polish.py`, `conversation_repair.py`, `guardrails.py`,
`language_runtime.py`, `language_service.py`, `language_detector.py`,
`language.py`, `severity.py`, `capability_registry.py`, `provider_health.py`,
`llm_client.py`, `remediation_policy.py`, `professional_workflows.py`; plus the
golden/real-UI/root-quality test suites (read only).

---

## A. Evidence-sensitive provider gate

**1–2. Where / centralized?** Scattered across four modules, no single owner:
- `severity.is_severity_breakdown_request()` + `severity.bare_severity_followup()`
  (concept routing).
- `intent_router._is_severity_distribution_question()` and the bare-severity
  follow-up branch.
- `planner.heuristic_plan()` `requires_evidence`/`is_severity_distribution_request`.
- `service._is_evidence_sensitive_question()` — the only actual *gate*, placed
  immediately before `generate_general_answer()` (the free provider-final call)
  in `_handle_chat_impl` under `if plan.task_type == "general"`.

**3. What is classified evidence-sensitive?** `service._is_evidence_sensitive_question`
requires an evidence *noun* (`alert(s)`, `finding(s)`, `severity`, `posture`,
`risk score`, or a detected severity) **and** a *quantity/list* term
(`how many`, `count`, `divide`, `breakdown`, `distribution`, `list`, `top`,
`total`…). Definitional openers ("what is severity") are exempted.

**4. What can still reach provider-final?** Explanation-style questions that
assert a DSPM fact without a quantity word:
- "why is this high?", "why did it classify this as medium?", "is this critical?"
  — a severity noun is present but no quantity term, so the gate returns False.
  These reach `generate_general_answer` unless a *selected finding* exists (in
  which case the planner's `is_risk_request` path catches them with evidence).
  With no selected finding, the model can rationalize a severity it never
  verified.
- Any evidence turn the planner routes to `task_type == "general"` that uses a
  synonym outside the noun/quantity lists (e.g. "how risky is the environment",
  "give me the security posture rundown").

**5. Context-aware?** No — `_is_evidence_sensitive_question` reads the current
message only. It does not consult `last_count_scope_severities`,
`active_task_frame`, or `last_answer_type`, so a bare "and the rest?" after a
breakdown is not recognized as evidence-sensitive.

**6. Protects all count/severity/finding/scan/file/risk-score?** Counts,
severity, findings, breakdowns: yes (post root-quality pass). Scan-level and
file-level and risk-score *explanation* questions: only when a quantity term or
selected finding is present. Not uniformly.

**7. Safest architecture.** Make evidence-sensitivity a **first-class typed
classifier** (see section H) that runs **once, centrally, before any provider
call**, keyed on *"would the answer assert a DSPM fact?"* (noun/topic OR
inherited task-frame scope), not on quantity words. Output an
`EvidenceMode ∈ {none, required, optional}` on the Situation; the dispatcher
refuses provider-final whenever `EvidenceMode == required` and no evidence tool
ran.

**8. What the model may do after evidence is fixed.** Verbalize an
evidence-backed structured answer into natural language (facts frozen), classify
ambiguous intent (arbiter JSON), and answer non-DSPM/definitional/social turns.
It must never originate counts, severities, findings, or file contents.

---

## B. Contextual follow-up

**1. State stored after evidence answers.** `_meta_no_provider_response` and the
severity/list handlers persist `last_answer_type`, `last_result_type`,
`last_count_scope_severities`, `last_count_scope_scan_id`,
`last_requested_severity/limit`, `last_shown_items`,
`last_answer_structured_payload`, and (for scoped detail) `active_task_frame`.

**2. Typed?** Partially. `task_frame_controller.TaskFrame` is a clean typed
frame (scope, action, selection_policy, safe_summary). But the count/severity
follow-up path I inspected in `intent_router`/`planner` reads the **raw dict
keys** (`last_count_scope_severities`, `last_result_type`) directly, not the
TaskFrame. So there are two parallel follow-up mechanisms.

**3–5. Which follow-ups resolve / fail?**
- Resolve: `low?`, `and high?`, `what about medium` (via
  `severity.bare_severity_followup` + count context); `başqa biri` / "another
  one" / ordinal / "from those" (via `TaskFrame` + `situation_classifier`
  `context.*`); scoped detail continuations in Azerbaijani ("ver də", "onu ver").
- Fail / weak: generic English short follow-ups without a severity token —
  "why?", "that one?", "and the rest?", "explain it", "what about it?" — because
  `TaskFrame._is_short_continuation` and `_is_detail_request` are dominated by
  **Azerbaijani** phrase lists (`ver de`, `dedim axi`, `haqqinda`, `basqa`) with
  sparse English coverage, and the severity helpers only fire on severity tokens.

**6. Deterministic or AI-assisted?** Deterministic phrase/heuristic matching in
both mechanisms. The situation arbiter (LLM) exists but only fires for
`unknown.needs_ai_arbiter` after deterministic candidates fail — it does not
resolve typed follow-up scope.

**7. Clean architecture.** One typed `TaskFrame` as the single follow-up memory;
a small **language-neutral** follow-up classifier (pronoun/continuation/ordinal/
another/why-scope) that resolves against the frame; and the LLM arbiter used
only to disambiguate genuinely ambiguous references, returning a *reference*
(which frame slot), never a fact.

---

## C. Correction recovery

**1. Where detected?** In at least six places with overlapping phrase lists:
`route_dispatcher.detect_wrong_route_complaint / detect_why_previous_answer /
detect_count_conflict_explanation`, `service._detect_complaint_about_wrong_route
/ _detect_why_previous_answer / _detect_count_conflict_explanation`,
`planner._is_wrong_route_complaint / _is_why_previous_answer_question /
_is_count_conflict_question`, `situation_classifier._add_complaints`,
`situation_guardrails._is_wrong_route_recovery /
_is_conversation_tracking_complaint`, `task_frame_controller._is_correction`,
and `conversation_repair.detect_*`.

**2. First-class route?** There is a *dispatch priority* for it
(`route_dispatcher.RoutePriority.WRONG_ROUTE_COMPLAINT / COUNT_CONFLICT_…`) and a
`TaskFrameResolution.correction_recovery` flag, but the *handling* is a set of
hardcoded template renderers (`service._render_wrong_route_complaint`,
`_render_why_previous_answer`, `_render_count_conflict_explanation`,
`_LANGUAGE_COMPLAINT_ANSWERS`) — not a controller with a typed correction model.

**3. Can it identify the previous answer?** Partially — `last_answer_text`,
`last_answer_type`, `last_answer_structured_payload` are stored, and
count-conflict recovery reads them. But most correction renderers ignore the
stored previous answer and emit a generic acknowledgement.

**4. Re-check evidence?** Only in the one path added in the root-quality pass:
`service._wrong_route_complaint_answer` → `_severity_breakdown_answer` when the
complaint quotes severity numbers (`_severity_correction_requested`). Other
correction types (wrong list, wrong finding, wrong language) do not re-derive.

**5. Avoid repeating the wrong route?** Only structurally — because these
detectors run early in `_handle_chat_impl`/`route_dispatcher` before the
list/count routes. There is no explicit "do not re-run the route the user just
rejected" memory (`conversation_state.mark_failed_route` exists but is not
consulted by the routers).

**6. Reusable Correction Controller?** No. The concept is spread across
`conversation_repair.py`, `route_dispatcher`, `service`, `planner`, and
`task_frame_controller`.

**7. Robust flow.** A single `CorrectionController` taking
`(message, previous SituationDecision, previous answer payload)` → typed
`CorrectionType ∈ {wrong_fact, wrong_list, wrong_scope, wrong_language,
too_long, too_short, repeated, misunderstood_intent}` → action:
re-check evidence (wrong_fact/list/scope), re-render in the correct language
(wrong_language), shorten/expand (length), vary wording (repeated), or ask one
clarification (misunderstood). It records the rejected route in state so the
dispatcher will not re-select it, and — for fact-free acknowledgements — routes
through the verbalizer for natural phrasing.

---

## D. Real UI transcript regression

**1. Which tests simulate the real frontend/session?**
- `tests/test_english_first_real_ui_regression.py` and
  `tests/test_chat_language_selector_backend.py` drive the **FastAPI HTTP path**
  (`/api/v1/copilot/chat`) with `selected_language` / `selected_language_source`,
  including **stale `selected_language="az"`** payloads — the closest to real UI.
- `tests/golden/harness.py` (+ `test_golden_transcript_harness.py`,
  `test_golden_real_conversations.py`, `test_golden_situation_intelligence.py`)
  replays multi-turn transcripts through `handle_chat` with a seeded scan,
  mocked provider, audit capture, and forbidden-string/language invariants.
- `tests/test_root_quality_invariants.py` (this branch) encodes the real
  transcript class as product invariants with dynamically computed counts.

**2. Which bypass the real UI path?** The golden harness and root-quality tests
call `handle_chat` directly, so they exercise the service pipeline but **not** the
router serialization or the router-level `selected_language_source` plumbing.
Only the two HTTP tests above cover that boundary.

**3. Stale selected_language tested?** Yes, in
`test_english_first_real_ui_regression.py` (the fix that made legacy/absent
selected-language non-authoritative). Good coverage for language; not replicated
for stale *task-frame* or *count-scope* state.

**4. Real transcripts as invariants?** Yes for the language + severity-breakdown
+ correction classes (root-quality + golden). Not yet for: explanation-style
evidence questions (section A gap), generic English follow-ups (section B gap),
non-severity correction types (section C gap).

**5. Reusable replay harness?** Yes — `tests/golden/harness.py` is a genuine,
reusable, data-driven replay harness with invariant assertions. It is the right
foundation; it is under-populated relative to the known failure classes.

**6. What to add.** (a) Route the golden harness's transcripts through the HTTP
router variant too, so `selected_language_source` is covered end-to-end. (b) Add
transcript cases for the section A/B/C gaps. (c) Assert audit invariants
(`provider_final_called`, `evidence tool used`, `controlled_verbalizer_called`)
per turn, not just visible strings.

---

## E. Role/task routing

**1–2. How many layers / authority.** Six, in `_handle_chat_impl` order:
1. `intent_router.route_message` → `IntentRoute` (contract routes, `language`).
2. `planner.heuristic_plan` + `plan_request` (LLM) → `RoutePlan` (stringly-typed
   `TaskType`).
3. `route_dispatcher.dispatch` → `RouteDecision` (typed, priority enum) —
   **the primary authority** for early routes; `dispatch_decision` gates most
   branches.
4. `situation_classifier.classify_situation` → `SituationDecision` (typed,
   candidate/policy) — mostly **metadata bridge** + deterministic answers when
   `dispatch_decision is None`.
5. `fast_situation_arbiter` → response *mode* for short/casual/typo inputs.
6. `situation_arbiter` (LLM) → ambiguous situation disambiguation only.

**3. Overlap.** Complaint/correction detection (section C), severity detection
(`severity_from_text`, `situation_classifier._severity_terms`,
`intent_router._mentioned_severities`, `planner._mentioned_severities`), and
capability/social detection all exist in 3–5 of these layers with divergent
phrase lists.

**4. Typed vs stringly-typed.** `RouteDecision`, `SituationDecision`,
`TaskFrame` are typed. `planner.RoutePlan.task_type` is a `Literal[...]` string
union consumed by long `if task_type == "…"` ladders in `service.py` — the
stringly-typed spine of the runtime.

**5. Auditable?** Yes, richly — `route_dispatcher.decision_metadata`,
`situation_*` metadata, and `_trace_plan` emit route/priority/signals. Auditing
is a strength.

**6. Where one layer overrides another.** `situation_classifier`'s deterministic
answer only fires `if dispatch_decision is None`; the planner runs only if no
earlier `dispatch`/contract/canned route returned. Precedence is explicit but
**implicit in code order**, not in one policy table — a change in one layer can
silently shadow another.

**7. Future hierarchy.** One pass: `LanguageDecision` → **single
SituationClassifier** (absorbing intent_router + route_dispatcher +
fast_arbiter candidate-building) → typed `SituationDecision` carrying
`EvidenceMode`, `TaskFrame` ref, and `CorrectionType` → deterministic renderer
or (fact-free) verbalizer → guardrails/polish. The LLM arbiter stays as the
tie-breaker only. `planner`'s heuristic ladder folds into the classifier;
`RoutePlan.task_type` becomes an enum.

---

## F. Controlled verbalizer reachability

**1. Which routes use it?** Two entry points:
- **Fast verbalizer** (`service._verbalize_canned_social_draft` →
  `verbalizer.run_fast_verbalizer`): only when a *canned* answer was produced
  **and** `situation_decision.situation_id ∈ _VERBALIZER_ELIGIBLE_SOCIAL_IDS`
  (greeting/status/thanks/praise-class social IDs). Very narrow.
- **Controlled verbalizer** (`controlled_verbalizer.finalize_brainmap_answer`)
  runs as a **post-processing wrapper** in `handle_chat` on every response — but
  is gated by `_controlled_verbalizer_runtime_block_reason`.

**2–3. What bypasses / uses deterministic only.**
`_controlled_verbalizer_runtime_block_reason` (service.py:3236) **force-blocks**
the verbalizer for brainmap families `DSPM_FACTUAL, TASK_FRAME,
PROFESSIONAL_WORKFLOW, SCAN_OPERATION, ARTIFACT, MODEL_PROVIDER_STATUS, UTILITY`;
for any answer with sources/canonical/evidence; for provider-final or
`task_type == "general"`; and for a long list of task prefixes (`severity_`,
`count_`, `critical_`, `selected_`, `aggregate_`, `artifact_`, `scan_`,
`remediation_`, `risk_`, `finding_`, `fix_`, `manager_`, `technical_`,
`professional_`) **plus meta tasks** (`why_previous_answer`,
`complaint_about_wrong_route`, `cancel_current_topic`, `language_switch`). The
integrated benchmark confirmed `controlled_verbalizer_called=false` on every
transcript turn.

Net: the verbalizer is effectively reachable only for SOCIAL / CAPABILITY /
EDUCATIONAL / some ASSISTANT_BEHAVIOR_META families that escape the prefix list.

**4. Prevented from changing facts?** Yes — blocked entirely for evidence, and
`validate_verbalized_answer` + brainmap `must_not_say` + polish would catch
leakage even if reached. This is the right safety posture.

**5. Fallback B-plan only?** Yes — deterministic variants are the timeout/failure
path (`controlled_verbalizer._expanded_fallback_variants`, 3s budget).

**6. Provider health/timeout.** `provider_health` circuit breaker + per-call
timeouts; verbalizer has its own short budget and falls back to variants.

**7. What feels scripted.** Meta/correction/language answers
(`why_previous_answer`, `complaint_about_wrong_route`, `language_complaint`,
`count_conflict`) are hardcoded template dicts (`_LANGUAGE_COMPLAINT_ANSWERS`,
`_PREV_ANSWER_CANNOT_RECREATE`, `_render_why_previous_answer`,
`_render_wrong_route_complaint`) **and blocked from the verbalizer** — so they
are identical every time and read like a script.

**8. Feel like a real AI without hallucination risk.** Split the block into
"fact-block" vs "wording-block". Keep the hard block for any answer that
*asserts* DSPM facts. **Allow** the verbalizer to re-word **fact-free**
acknowledgements (correction/complaint/language/meta/clarification) from a
brainmap whose `must_say` is the acknowledgement and `must_not_say` includes all
findings/counts — natural, varied, still non-hallucinatory.

---

## G. Typed Situation / TaskFrame

**1–2. Typed objects exist?** Yes: `situation_policy.SituationDecision` /
`SituationCandidate` (typed, policy-backed) and `task_frame_controller.TaskFrame`
(typed, safe, size-capped). Good building blocks.

**3–4. Coherent or scattered?** Scattered. State lives in **three parallel
representations over the same session dict**:
- the raw `session_context` dict (`current_item`, `last_shown_items`,
  `last_count_scope_severities`, `last_answer_*`, …) — the actual persisted store;
- `conversation_state.ConversationState` — a *typed adapter view* over that dict;
- `task_frame_controller.TaskFrame` — persisted under `active_task_frame` **and**
  duplicated under `conversation_state_v2.active_task_frame`;
- plus per-turn `metadata` dicts threaded through service locals.

Selected finding (`current_item`/`last_item`), previous task (`active_task_frame`
vs `last_answer_type`), evidence mode (implicit), correction context
(`correction_recovery` flag + scattered detectors), and language
(`LanguageDecision` + `selected_language` + `last_answer_language` +
`language_preference_locked`) are each represented in more than one place.

**5. Future typed Situation fields.** `message`, `normalized`,
`language_decision`, `situation_id`/family/subtype, `confidence`,
`evidence_mode`, `provider_final_allowed`, `task_frame_ref`, `correction`,
`signals`, `route_source`.

**6. Future typed TaskFrame fields.** Already close: keep
`frame_id/action/scope/selection_policy/scan_id/metric/safe_summary`; add
`evidence_mode`, `last_rendered_answer_ref`, `rejected_routes`,
`pending_clarification`.

**7. How typing reduces bugs.** A single typed Situation carrying `evidence_mode`
and `task_frame_ref` removes the need for each router to re-derive severity,
scope, and evidence-sensitivity from raw text — eliminating the divergent
phrase-list drift that produced the original hallucination and follow-up bugs.

---

## H. EvidenceSensitive classifier

**1. Current form.** A **helper/heuristic**
(`service._is_evidence_sensitive_question`) plus overlapping detectors in
`severity`, `intent_router`, and `planner`. Not first-class, not centralized.

**2. Inputs it should consider.** Current message; detected DSPM topic (count,
severity, finding, scan, file, risk-score, breakdown, distribution, *why/how
risky* explanation); inherited `TaskFrame`/`last_count_scope` scope; whether a
selected finding is in play.

**3. Current message only or context too?** Should use **both** — a bare
follow-up ("and the rest?", "why though?") is evidence-sensitive only given the
prior task frame.

**4. Run before provider-final every time?** Yes — it must be the single gate in
front of *every* provider-final/general path, not just the one general branch.

**5. Outputs.** `EvidenceMode ∈ {none, required, optional}` + the DSPM topic +
required tool hint (count / distribution / list / detail / risk-explanation).

**6. Interaction with tools/renderer.** When `required`, the dispatcher must
route to the matching evidence tool + deterministic renderer (facts frozen), and
**refuse** provider-final if no tool ran. When `optional`, provider may verbalize
around retrieved evidence. When `none`, provider/verbalizer may answer freely.

---

## I. Correction controller

**1. First-class?** No (see section C).

**2. Correction types present in code (scattered).** wrong factual answer
(`count_conflict`, `_severity_correction_requested`), wrong list / wrong route
(`wrong_route_complaint`, `did_not_want_that`, `ne_elaqe`), wrong language
(`language_complaint`), too long / too short (`response_too_long_feedback` /
`response_too_short_feedback` → `preferred_verbosity`), repeated
(`repeated_answer_complaint`), misunderstood intent (`why_misunderstood`,
`why_answered_this`). All exist but as independent detectors + templates.

**3. State needed to recover.** previous `SituationDecision`, previous answer
payload (`last_answer_structured_payload`/`text`/`type`), the rejected route id,
and the active `TaskFrame`.

**4. Re-check evidence.** For wrong_fact/wrong_list/wrong_scope: re-run the
matching evidence tool and re-render (as `_wrong_route_complaint_answer` does for
severity only) — generalize to all evidence corrections.

**5. Apologize when.** Brief acknowledgement for wrong_fact/wrong_route/
wrong_language; not for length/repeat (just comply).

**6. Ask clarification when.** misunderstood_intent with no recoverable previous
scope.

**7. Avoid repeating a route when.** Always record the rejected route
(`mark_failed_route`) and have the dispatcher exclude it for the next turn.

---

## Key architecture risks

1. **Phrase-list drift across six layers** (correction, severity, language,
   capability re-detected everywhere) → the same class of bug reappears whenever
   one list is updated and the others are not. *Highest structural risk.*
2. **Evidence gate is a single bolt-on helper keyed on quantity words** →
   explanation-style DSPM-fact questions can still reach provider-final. *Highest
   correctness/hallucination risk.*
3. **Verbalizer blocked for fact-free meta/correction answers** → scripted UX and
   brittle template maintenance. *Highest UX risk.*
4. **Triple state representation** (dict / ConversationState / TaskFrame /
   metadata) → follow-up and correction context desync. *High maintainability +
   correctness risk.*
5. **`service.py` is a 6074-LOC god module** mixing routing, rendering, evidence,
   state, and audit → every change is high-blast-radius. *High maintainability
   risk.*
6. **Azerbaijani-phrase dominance in `TaskFrame` and `situation_classifier`** →
   English follow-ups underperform, re-creating "AZ is privileged" symptoms at
   the follow-up layer even though `LanguageDecision` is English-first. *Medium
   language risk.*

See `docs/targeted_runtime_code_debt_report.md` for the ranked cleanup plan.
