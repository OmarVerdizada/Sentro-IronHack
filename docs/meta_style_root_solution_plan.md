# Meta / Style / Language — Root Solution Plan

Date: 2026-07-05
Branch: `copilotv2` (main untouched, no push)
Scope: **analysis + design only**. No runtime code changed. No dependencies added.
Input report: `docs/current_meta_style_language_failure_deep_analysis_report.md`

---

## 0. TL;DR

The failing transcript is not a data bug. It is a **classification-taxonomy and fallback-boundary bug**. The pipeline has strong first-class handling for *DSPM evidence* and *scoped-finding* turns, but it has **no first-class understanding layer for "the user is talking about the assistant itself"** — repeated answers, verbosity/style preferences, language quality, model/provider status, and short clarifications about the previous answer. These messages currently scatter across `count_conflict_or_why_previous_answer`, `wrong_route_complaint`, `complaint`, or fall through to `generate_general_answer()` → provider → malformed Azerbaijani.

The fix is **not more regex per phrase**. It is a single new understanding layer — an **Assistant-Behavior Meta Controller** feeding a shared **Situation Taxonomy**, backed by an **AI Situation Arbiter** for the ambiguous residue, with a **provider-final policy gate** that structurally forbids provider output for meta/style/clarify turns.

---

## 1. What is the real architectural root cause?

There are four compounding structural causes, in priority order:

**RC1 — Missing "assistant-referential" category axis.**
Every routing layer (`intent_router`, `route_dispatcher`, `situation_guardrails`, `fast_situation_arbiter`, `planner`) classifies along two axes: *is this DSPM data?* and *is this social small-talk?*. There is no third axis: *is the user commenting on my own behavior / output / preference / status?* Because that axis does not exist, assistant-referential turns are force-fit into the nearest existing bucket:
- `Ozaman niyə salam dedikdə eyni cavabı verirsən` → `detect_why_previous_answer` (route_dispatcher.py:168) → `meta_no_provider` → `_render_why_previous_answer` which is hardcoded to the *selected-finding / count* explanation (service.py:813).
- `Nə deyirsən anlamadım` → `complaint` → `_complaint_repair_answer` (service.py:170), also selected-finding shaped.
- `Çox uzun uzadı cavab verirsən` → matches nothing → provider fallback.

**RC2 — Provider-final is the default sink, not an opt-in.**
The service treats "no deterministic route matched AND `not plan.requires_evidence`" as license to call `generate_general_answer()` → `_call_ollama_with_language_retry()` → `_finalize_visible_answer()` (which may even translate the provider English into malformed Azerbaijani). Provider access is currently gated only by **`provider_health`** (is the model *alive*), never by **category** (is provider output *appropriate*). Meta/style/clarify turns are exactly the turns where provider output is both unnecessary and dangerous, yet nothing blocks them structurally.

**RC3 — Preference state is write-once, read-never.**
`UserPreferenceState.preferred_verbosity` exists and serializes (conversation_state.py:219, 356; audit allow-listed at audit.py:345), but it is only *written* on the `prof.CONDENSE` path (service.py:1490) and is **never consumed** by any length policy. `conversation_polish._length_policy` uses route-based budgets, not the stored preference. So even if "too long" were classified, nothing would apply it on the *next* turn.

**RC4 — Detection is folded/normalized per-module, never centralized.**
`fast_situation_arbiter._fold`, `provider_health._fold`, `language_service.normalize_for_intent`, and `situation_classifier` each maintain their own fold tables and phrase lists. `is_model_status_question` (provider_health.py:196) knows `ollama isleyir` but not `model isleyir`; the arbiter knows greetings but not "you repeat yourself." The same Azerbaijani/Turkish variance problem is re-solved (incompletely) in every module. There is no shared cross-lingual normalization + signal-extraction step that all classifiers consume.

**Net:** important-but-short/ambiguous messages are silently downgraded to "unimportant → provider" instead of being escalated to the right understanding layer.

---

## 2. What unified category/taxonomy is missing?

A first-class family `ASSISTANT_BEHAVIOR_META`, sitting **beside** (not inside) DSPM and social families, defined once and consumed by dispatcher, service, polish gate, and audit. Adopt the report's Section G table as the canonical enum:

```text
ASSISTANT_BEHAVIOR_META
  repeated_answer_complaint        provider=NO   updates social-repetition diagnostic
  response_too_long_feedback       provider=NO   sets preferred_verbosity=short
  response_too_short_feedback      provider=NO   sets preferred_verbosity=detailed
  style_preference_update          provider=NO   sets preferred_framing / style flags
  poor_language_quality_feedback   provider=NO   marks last-answer language issue
  explain_previous_response        provider=NO   uses last_answer_text
  clarify_previous_response        provider=NO   uses last_answer_text ("nə?", "anlamadım")
  answer_quality_complaint         provider=NO   marks last_failed_route
  internal_note_leakage_complaint  provider=NO   marks leakage
  model_status_question            provider=NO   reads provider_health snapshot only
```

Each category carries fixed metadata: `assistant_meta_subtype`, `provider_allowed=False`, `uses_previous_answer`, `expected_length`, and any `state_update` it performs. Category is a *typed decision object*, not a string scattered across handlers.

**Key design rule:** the category owns the *provider policy*, the *state update*, and the *length budget*. Handlers only render.

---

## 3. What should the new Assistant Behavior Meta Controller do?

Create `backend/copilot/assistant_behavior_meta.py` (new), modeled on the existing `situation_guardrails.py` / `fast_situation_arbiter.py` shape (pure, typed, zero-provider, `to_metadata()`).

Responsibilities:

1. **`classify_assistant_meta(message, conversation_state) -> AssistantMetaDecision | None`** — returns a typed decision covering the 10 categories above, or `None` to defer. Uses shared normalization (see §8), signal groups (not one-regex-per-phrase), and previous-answer context.
2. **Own the provider policy**: every returned decision is `provider_allowed=False`.
3. **Own state mutations** declaratively: e.g. `response_too_long_feedback` returns `state_updates={"preferred_verbosity": "short"}`; the service applies them uniformly (fixing RC3's write-once problem by centralizing the write).
4. **Render deterministically** via a small renderer map keyed by subtype — replacing the misused `_render_why_previous_answer` / `_complaint_repair_answer` templates for these classes.
5. **Attach previous-answer context** for `explain_previous_response` / `clarify_previous_response` by reading `last_answer_text` (already stored at service.py:1001 / session_context.py:316).

Dispatcher wiring: add priority band **`ASSISTANT_BEHAVIOR_META = 96`** in `route_dispatcher.RoutePriority` — **above** `LANGUAGE_COMPLAINT (95)` and the `COUNT_CONFLICT_OR_WHY_PREVIOUS_ANSWER (84)` / `WRONG_ROUTE_COMPLAINT (82)` bands that currently steal these turns, but **below** `P0_SITUATION_GUARDRAIL (98)` and `MALFORMED_OUTPUT_COMPLAINT (100)` so scan-boundary and malformed-output complaints keep precedence. Register a `detect_assistant_meta` candidate delegating to the new module, with handler `assistant_behavior_meta`.

Narrowing note: `_render_why_previous_answer` and `_complaint_repair_answer` must be **narrowed** to only genuine selected-finding/count hijacks (report §E, non-goal in §K), otherwise the new controller and the old templates will fight over the same turns.

---

## 4. Where should the AI Situation Arbiter be used, and where not?

Principle: **deterministic-first, arbiter-for-residue, provider-never-for-meta.**

**Use the AI Situation Arbiter (a constrained, structured, no-think classifier — NOT free generation) only when:**
- The Meta Controller and existing deterministic layers all return `None`, AND
- The message is not a clean DSPM evidence ask (planner handles those), AND
- It is ambiguous between two+ meta/social/clarify categories, OR is short-but-non-trivial and could be assistant-referential.

The arbiter's **only output is a category label + confidence** from the fixed taxonomy (§2) plus social/DSPM/unknown. It **never writes the visible answer.** A deterministic renderer produces the text. This keeps "AI decides *what*, backend renders *how*" (the CLAUDE.md §7 model).

**Do NOT use the arbiter for:**
- Anything the Fast Situation Arbiter or Meta Controller already classifies with high confidence (greeting, status, thanks, praise, capability-typo, the 10 meta categories) — those stay zero-model.
- Producing final prose for any meta/style/clarify turn.
- Model-status questions — those are pure snapshot reads, deterministic.

**Speed contract:** the arbiter is invoked at most once per turn, only after cheap deterministic checks miss. If `provider_health` circuit is open, the arbiter is skipped and the turn falls to a deterministic `unknown_short_input` / `clarify_previous_response` safe answer — never to provider.

This directly answers the task's decision list: *Is this DSPM data? assistant meta? style? model status? short clarification? ambiguous→arbiter? provider-final allowed?* — each is a labeled branch, and only the last branch (genuinely ambiguous, novel, non-meta) can reach provider, and only when healthy.

---

## 5. How should provider final be blocked for meta/style/clarification?

Introduce a single **provider-final policy gate** — a `provider_final_allowed(category, provider_health) -> (bool, reason)` decision consulted at the one place provider-final is issued (`generate_general_answer()` call site, service.py ~4841). Today the guard is only `provider_health.allow_provider_call()`. Add a **category guard in front of it**:

```text
if category in ASSISTANT_BEHAVIOR_META            -> deny (reason=meta_style_no_provider)
if situation in {social.*, model_status}          -> deny (already deterministic)
if fast_situation.provider_allowed is False        -> deny (reason=fast_situation_suppressed)
if plan.requires_evidence and retrieval_used        -> allow constrained final renderer only
else (genuine general Q, healthy provider)          -> allow
```

Also block the **translation-of-provider-output** path for these categories: `_finalize_visible_answer()` must not call `translate_to_azerbaijani` on meta/style output (report §E, service.py:243) — deterministic local Azerbaijani only. Record `provider_forbidden_reason` in audit for every suppression so the failing transcript becomes debuggable.

This is the P0 lever: it converts "provider is the default sink" (RC2) into "provider is opt-in for evidence/genuine-general only."

---

## 6. How should style preference memory work?

Fix the write-once/read-never gap (RC3) with a **write path + read path**:

**Write** (`assistant_behavior_meta` → service applies `state_updates`):
- `response_too_long_feedback` / `uzatma` / `çox uzun` / `bu qədər yazma` → `preferred_verbosity="short"`.
- `response_too_short_feedback` / `daha ətraflı` → `preferred_verbosity="detailed"`.
- `style_preference_update` (`bulletlə yaz`, `rəsmi yaz`, `sadə dildə`) → `preferred_framing`.
- Persist through the existing `UserPreferenceState` (conversation_state.py:218-224, 446-447) — no new storage.

**Read** (make the preference *actually apply*):
- `conversation_polish._length_policy` must consult `preferred_verbosity` and shrink the budget (e.g. `short` → cap social/meta answers to 1 sentence, DSPM answers keep evidence lines but drop preamble). This is the missing consumer.
- The Meta Controller acknowledges immediately and briefly: `"Oldu, daha qısa cavab verəcəyəm."` — one sentence, zero-provider.

Guardrails: preferences are per-conversation, sanitized (already capped by `_safe_text`), never store raw content, and default to `default` for old sessions (backward-compat already present).

---

## 7. How should "nə?" / "what?" attach to previous assistant output?

`last_answer_text` is already stored (service.py:1001, session_context.py:316) and `language_understanding` already computes a `previous_answer_clarification` signal (report §E) — the signal is simply **dropped** because no handler consumes it.

Design:
- Meta Controller category `clarify_previous_response` fires on bare short confusion tokens (`nə?`, `nə dedin?`, `başa düşmədim`, `anlamadım`, EN `what?`, `huh?`) **when `last_answer_text` exists**.
- Handler re-states the previous assistant answer in ≤45 words, in the locked language, zero-provider. If the previous answer was itself flagged as low-quality/leakage (see `poor_language_quality_feedback` / `internal_note_leakage`), it apologizes and offers a clean re-render instead of echoing garbage.
- If `last_answer_text` is **absent** (first turn), degrade to `unknown_short_input` clarify prompt — still zero-provider.

Boundary: this must run **before** `TaskFrameController`'s short-continuation resolver only when there is no active scoped DSPM task frame. If an active `TaskFrame` owns the turn (e.g. "one MEDIUM alert" pending), a bare "hə" / "ver də" still belongs to the frame (P1 behavior preserved). So: `clarify_previous_response` only claims the turn when the previous answer was social/meta/general or flagged bad — not when a DSPM frame is pending.

---

## 8. How should this work across Azerbaijani, English, Turkish-like, and similar phrasing?

Root-level fix for RC4: a **shared normalization + signal-extraction module** that every classifier consumes, instead of N private fold tables.

- Consolidate `_fold` (fast_situation_arbiter, provider_health) + `normalize_for_intent` (language_service) into one `language_service.fold_for_intent()` that: lowercases, accent-folds Azerbaijani diacritics, `collapse_repeats`, and maps common **Turkish→Azerbaijani cognates** already partially handled in language_service (`çok→çox`, `iyi`, `hazırım→hazıram`).
- Classify on **semantic signal groups**, not literal phrases. Example groups (each matched over the folded string, so AZ/EN/TR variants collapse):
  - `LENGTH_TOO_LONG = {uzun, uzatma, uzadirsan, cox yazirsan, too long, cok uzun}`
  - `REPEAT_COMPLAINT = {eyni cavab, tekrar, yene eyni, same answer, repeating}`
  - `CLARIFY = {ne, ne dedin, anlamadim, basa dusmedim, what, huh, sorry?}`
  - `MODEL_STATUS = {model, ollama, provider} × {isleyir, isleyirmi, aktivdir, calisiyor, is running, up, down, isleyir?}`
- Because signals are folded + collapsed, `model işləyir?`, `model isleyir`, `model çalışıyor` (TR), and `model up?` all land in `MODEL_STATUS` — closing the `hal hazırda model işləyir?` gap (report turn 5) at the root rather than by adding one phrase.
- Cross-lingual answers still respect the **locked UI language** at render (LanguageService.enforce_language). Detection is language-agnostic; rendering is language-locked.

This is how new languages/phrasings get coverage "for free": add cognates to the shared fold + signal groups, not new regex to five modules.

---

## 9. Which files should be changed in the next implementation prompt?

New:
- `backend/copilot/assistant_behavior_meta.py` — Meta Controller + typed `AssistantMetaDecision`.
- (optional P4C) `backend/copilot/situation_arbiter.py` — constrained no-think category arbiter, if not folded into `fast_situation_arbiter`.

Modified:
- `backend/copilot/route_dispatcher.py` — add `ASSISTANT_BEHAVIOR_META=96` priority + `detect_assistant_meta` candidate + handler mapping.
- `backend/copilot/service.py` — wire controller before count/why/complaint handlers; narrow `_render_why_previous_answer` and `_complaint_repair_answer`; apply `state_updates`; add category provider-final gate at the `generate_general_answer` site; block provider translation for meta output.
- `backend/copilot/provider_health.py` — expand `is_model_status_question` via shared signal group (neutral positive `model işləyir?`), and ensure model-status beats assistant self-status.
- `backend/copilot/conversation_state.py` — no schema change likely; confirm `preferred_verbosity`/`preferred_framing` write points.
- `backend/copilot/session_context.py` — ensure `last_answer_text` + `social_repetition_count` survive UI/session paths (repeated-greeting bug).
- `backend/copilot/conversation_polish.py` — consume `preferred_verbosity` in `_length_policy`; add meta/style provider-replacement rule; broaden malformed-AZ quality gate (guarded).
- `backend/copilot/language_service.py` — consolidated `fold_for_intent()` + Turkish cognate map + signal groups; language-quality-feedback subcategory.
- `backend/copilot/fast_situation_arbiter.py` — route `unknown_short_input` toward `clarify_previous_response` when `last_answer_text` exists.
- `backend/copilot/audit.py` — allow-list `assistant_meta_subtype`, `provider_forbidden_reason`, `preferred_verbosity_updated`, `uses_previous_answer`, `language_quality_issue`.

---

## 10. Which tests and golden transcripts are required?

New unit suites:
- `tests/test_assistant_behavior_meta_routes.py` — one case per §2 category; assert `provider_call_count==0`, correct subtype, no selected-finding/count template for greeting/style complaints.
- `tests/test_style_preference_memory.py` — `çox uzun` / `uzatma` set `preferred_verbosity=short`; **next** answer is actually shorter (proves read path).
- `tests/test_clarify_previous_response.py` — `nə?` / `anlamadım` restate `last_answer_text`, zero-provider; degrade cleanly when no previous answer; do NOT steal an active DSPM `TaskFrame` turn.
- `tests/test_malformed_azerbaijani_quality_gate.py` — `ticaartdaam`, `Söyüyünüz`, `möjü`, `Öncəki çevirinin zəif Azərbaycan dili` are blocked/replaced.

Extend:
- `tests/test_model_status_route.py` — `hal hazırda model işləyir?`, `model işləyir?`, `model hazırda işləyir?` all → `task_type=model_status`, provider 0.
- `tests/test_greeting_status_simple_fast_paths.py` — repeated `salam` varies across a **UI-like conversation-id path** (not just stable test id).

Golden transcript (P4E):
- `tests/test_golden_meta_style_language_failures.py` — replay the exact failing transcript with **provider patched to hard-fail on every meta/style/clarify turn**. Passing requires: greeting varies, model-status variants route, style feedback stored+applied, `nə?` explains previous output, no internal-note leakage, no malformed AZ visible. This is the regression anchor for the whole class.

Every meta test must assert **provider was never called** (patch `call_ollama` to raise).

---

## 11. Recommended implementation split (P4A–P4E)

- **P4A — Assistant Behavior Meta Controller + provider-final category gate** (highest value, P0). New module + dispatcher band 96 + narrow old templates + block provider for meta/style/clarify. Ships the biggest trust fix. Risk: medium.
- **P4B — Style preference memory (write + read)**. Wire `preferred_verbosity`/`preferred_framing` writes and make `_length_policy` consume them. Risk: medium.
- **P4C — Model-status variant expansion + shared fold/signal groups**. Consolidate normalization; `model işləyir?` and cross-lingual variants route to `model_status`; model-status beats self-status. Low risk, high clarity; also the foundation §8 depends on — consider doing the shared-fold part early.
- **P4D — Malformed-Azerbaijani quality gate expansion**. Broaden `conversation_polish` + `language_service` with allowlist/blocklist hybrid and route-aware replacement. Risk: medium-high (over-blocking) — ship behind the golden suite.
- **P4E — Golden meta/style transcript suite + repeated-greeting UI/session fix**. End-to-end regression anchor; fix `social_repetition_count` persistence across real conversation-id paths. Risk: low.

Suggested order: **P4C (shared fold first) → P4A → P4B → P4D → P4E.** Doing the shared normalization (P4C foundation) first means P4A/P4B/P4D all build on one signal layer instead of re-forking fold tables.

---

## 12. Non-goals (reaffirmed)

No one-regex-per-phrase; no provider for meta/style/clarify; no broadening the selected-finding complaint template (narrow it); no cloud/translation/embeddings/vector deps; no shell/Git/file/browser/MCP tools; do not touch `main`; do not push.
