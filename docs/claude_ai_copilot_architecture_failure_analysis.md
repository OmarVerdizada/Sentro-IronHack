# DSPM Copilot — AI Architecture Failure Analysis

**Type:** Analysis / report only — NO code was modified.
**Date:** 2026-07-02
**Branch:** copilotv2 (main untouched)
**Model:** Claude Opus 4.8
**Project:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`
**Obsidian vault:** the project folder itself (`.obsidian/` present at root)

> Scope note: this is an evidence-first read-only analysis. Every root cause below
> cites a real file/function/line. No fixes were applied. No secrets are reproduced.

---

## 1. Executive Summary

The Copilot is not failing because the AI model is weak. It is failing because
**a thick deterministic layer sits in front of the AI and answers first**, using
rigid pattern matching that (a) misclassifies intent, (b) ignores negation and
follow-up context, (c) cannot select a single/random/next finding, and (d) leaks
English + ASCII-Azerbaijani through fallback paths.

The AI (`planner.py` LLM planner) is deliberately bypassed for exactly the
compound/follow-up cases where reasoning is most needed. The routing order in
`service.handle_chat()` is:

```
1. route_message()          (intent_router.py)  → contract route  ← answers first
2. _handle_contract_route()                       → returns final answer, STOPS
3. get_canned_response()    (az_canned.py)        → answers second
4. plan_request()           (planner.py)          → heuristic first, LLM only if untrusted
```

Because steps 1–3 short-circuit and return, the LLM planner in step 4 rarely runs,
and when it does, `_HEURISTIC_TRUSTED_TASKS` and `_coerce_plan()` overwrite most of
its decisions with the heuristic result. **The deterministic layer is not a fast
path in front of the AI — it is a replacement for the AI.**

Seven concrete failure classes, all reproduced from the transcript:

1. **Greeting route returns a status answer.** `salam` → "Yaxşıyam, sağ ol…" because
   `_contract_answer_for_non_dspm()` hardcodes the greeting reply to a *how-are-you*
   sentence, and `intent_router` folds `salam` and `necesen` into the same `greeting`
   intent.
2. **Limit parser grabs the first number and ignores negation.** "10 ədəd high **vermə**
   … random **1 ədəd**" → shows 10, because `requested_limit()` returns the first
   `\d+ eded` match (10) and there is no negation handling.
3. **Random / single selection is impossible.** `get_findings_by_severity()` only does
   `sorted(..., reverse=True)[:limit]` — deterministic top-N. No `selection_mode`.
4. **"başqa biri" (another one) is unhandled.** No `another`/`next-unshown` intent exists;
   session memory has no unshown-pool or avoided-IDs, so it cannot pick a *different* item.
5. **Step-by-step remediation is one generic line.** The remediation renderer emits a
   single "rotate exposed secrets…" recommendation regardless of the detected data type.
6. **Selected Azerbaijani is not enforced.** Multiple fallback/translation paths emit
   English paragraphs or ASCII-Azerbaijani ("Secilmis…istifade etmirem…").
7. **"Translate the previous answer" is not a capability.** The phrase routes to a
   complaint/correction canned response; there is no `rerender_previous_answer` intent,
   and session memory only stores a truncated `last_answer_summary`, not the structured
   payload needed to faithfully re-render.

**Bottom line:** keep deterministic routes only for *unambiguous* single-turn cases
(greeting, status, capability, count, list, posture). Everything context-dependent
(random/single/next/another/translate-previous/compound teach) must go to an AI
**planner** that emits a *structured JSON plan* which the backend executes against an
allowlisted tool registry. The AI must plan and validate — not free-type the final answer,
and not be replaced by regex.

---

## 2. Evidence from the transcript

### 2.1 `salam` and `necəsən` → identical "Yaxşıyam, sağ ol…"

- **User:** `salam` / `necəsən`
- **Actual:** both → "Yaxşıyam, sağ ol. DSPM scan, finding, risk və remediation…"
- **Expected:** `salam` → a greeting ("Salam! Mən DSPM Copilot-am…"); `necəsən` → a status reply.
- **Root cause:**
  - `intent_router.route_message()` (`intent_router.py:135`) lists `necesen`/`netersen`
    **inside `greeting_patterns`**, so *how-are-you* collapses into `greeting`.
  - `service._contract_answer_for_non_dspm()` (`service.py:757`) hardcodes the AZ
    greeting answer to **"Yaxşıyam, sağ ol…"** — a status sentence, not a greeting.
  - This contract route runs (`service.py:1850`) *before* `az_canned.get_canned_response()`
    (`service.py:1864`), which actually has the correct `greeting` vs `status` split
    (`az_canned.py:126–170`). The correct canned answers are shadowed and never reached.
- **Subsystem:** intent_router + contract-route answer table (service.py).

### 2.2 "random high alert çıxart və nələr etməliyəm step by step" → 10 findings + 1 generic tip

- **Actual:** listed 10 HIGH findings with a single generic recommendation.
- **Expected:** exactly 1 HIGH finding + true step-by-step remediation, in Azerbaijani.
- **Root cause:** routes to `list_plus_remediation` / `severity_findings_list` with the
  default `limit or 5`→`10`; `random` and `step by step` carry no routing weight; the
  renderer appends one static "Tövsiyə: exposed secret dəyərlərini rotate et…" line
  (`service.py:_render_contract_list`, include_remediation branch, `service.py:843–849`).
- **Subsystem:** planner heuristics + list renderer.

### 2.3 "10 ədəd high **vermə** … random **1 ədəd** high alert ver" → 10 again

- **Root cause:** `planner.requested_limit()` (`planner.py:150`) iterates `_LIMIT_PATTERNS`;
  the first, `\b(\d+)\s+eded\b` (`planner.py:138`), matches **"10 eded"** and returns 10.
  The negation "vermə" (don't give) and the later "random 1 ədəd" are never considered.
- **Subsystem:** limit parser (no negation, first-match wins).

### 2.4 "1 ədəd random" → "Son skana görə 106 ədəd HIGH tapıntı var" (a count)

- **Root cause:** normalized "1 eded random" contains **"eded"**, which is in
  `count_terms` (`planner.py:355`). With `requested_severity=HIGH` inherited from session
  (`_severity_from_context`, `planner.py:212`), `severity_count_request` (`planner.py:359`)
  becomes true → task `severity_count` → count-only answer.
- **Subsystem:** planner — "ədəd" (meaning "piece/item") is misread as "count".

### 2.5 "başqa biri üçün yəni" (another one) → count / English

- **Root cause:** **no** `another`/`next-unshown` intent anywhere (grep for
  `basqa|another|next_unshown|unshown|avoid` in `backend/copilot` returns only unrelated
  matches). Session memory (`session_context.build_context`, `session_context.py:249`) has
  `last_shown_items` and `last_item` but **no `last_unshown_pool_ids`, no `avoided_ids`,
  no `last_selection_mode`**, so "a different HIGH finding" is unrepresentable.
- **Subsystem:** intent coverage + session schema.

### 2.6 Azerbaijani selected, output switches to English + ASCII-Azerbaijani

- **Actual:** "High-risk findings require immediate attention…" and
  "Secilmis finding kontekstini bu cavabda istifade etmirem…"
- **Root cause:** the complaint-repair text is authored in **ASCII-Azerbaijani** in
  `service._complaint_repair_answer()` (`service.py:150–158`); provider/LLM paths can emit
  English that the AZ translator only fixes on a best-effort basis, and on double failure
  `translator._safe_az_translation_fallback()` (`translator.py:262`) prepends
  "Mövcud dashboard məlumatlarına əsasən:". There is **no final hard language gate** that
  rejects non-AZ prose when `selected_language == "az"`.
- **Subsystem:** language enforcement (renderers + fallback + no terminal validator).

### 2.7 "Az əvvəl verdiyin cavabı azərbaycan dilində ver" → generic repair text

- **Actual:** returned the complaint/correction canned repair.
- **Expected:** re-render the *previous assistant answer* in Azerbaijani.
- **Root cause:** there is **no `rerender_previous_answer` / `translate_previous_answer`
  intent**. The nearest, `previous_answer_clarification`, maps to
  `complaint_or_misunderstanding` (`language.py:678`, `language_understanding.py:310`).
  Session stores only a sanitized/truncated `last_answer_summary` (500 chars,
  `session_context.py:286`) and **not** the structured payload, so faithful re-render is
  impossible even if the intent existed.
- **Subsystem:** missing capability + insufficient session memory.

---

## 3. Current architecture map (as-built)

```
Frontend (chat + language selector)
  → POST /api/v1/copilot/chat            backend/app.py
  → service.handle_chat()                backend/copilot/service.py:1808
      ├─ validate_input()                guardrails.py
      ├─ analyze_message()               language.py  → LanguageIntent
      ├─ understand_message()            language_understanding.py
      ├─ load_session_context()          session_context.py
      ├─ resolve target_language         service.py:1836 (_resolve_answer_language)
      ├─ route_message()                 intent_router.py:110  → IntentRoute
      ├─ _handle_contract_route() ⟵⟵⟵ ANSWERS & RETURNS for many intents (service.py:1017)
      ├─ get_canned_response()           az_canned.py  (only if contract route == None)
      ├─ plan_request()                  planner.py:774
      │     ├─ heuristic_plan()          planner.py:337   (deterministic, trusted)
      │     └─ call_ollama() planner      planner.py:792   (skipped if task in _HEURISTIC_TRUSTED_TASKS)
      ├─ execute task:
      │     ├─ compound workflow         workflow_executor.py
      │     ├─ FUNCTIONAL_TASKS / severity / list / selected-item → tools.py
      │     └─ general (no evidence)     generate_general_answer()
      ├─ _finalize_visible_answer()      → translate_to_azerbaijani()  translator.py
      ├─ validate_output()               guardrails.py
      ├─ save_session_context()          session_context.py
      └─ audit.log_interaction()         audit.py
  → ChatResponse
```

Key structural problem: **two independent deterministic classifiers** run before the
planner (`intent_router` for the "contract route", then `az_canned`), and a **third**
inside `planner.heuristic_plan`. They disagree (e.g. greeting), duplicate patterns, and
each can terminate the request. The LLM planner is gated behind `_HEURISTIC_TRUSTED_TASKS`
(`planner.py:735`) and its output is largely overwritten by `_coerce_plan()`
(`planner.py:694`).

---

## 4. Obsidian second-brain analysis

**Vault = project root** (`.obsidian/` present). Observations:

- **Root notes (9):** `PRODUCT_FEATURES.md`, `PROJECT_UPDATE_NOTES_v80.md`, `…v81.md`,
  `README.md`, `REPORT_EXPORT_TEMPLATES_v103.md`, `REPORT_EXPORT_UPGRADE_v102.md`,
  `SECURITY_AND_UI_FIXES_v101.md`, `UI_REDESIGN_NOTES.md`, `UI_REDESIGN_NOTES_v7.md`.
  → Version-suffixed pairs (`UI_REDESIGN_NOTES` vs `…_v7`, `…v80` vs `…v81`) are
  **overlapping/superseding** — classic stale-vs-current duplication.
- **`.base` files:** `Untitled.base`, `Untitled 1.base` — empty/placeholder Obsidian Bases.
- **`docs/` (~30 report files):** heavy duplication across `claude_*`, `codex_*`, and
  `*_final_*` audits (e.g. `claude_full_copilot_audit.md`, `codex_final_copilot_status_report.md`,
  `codex_final_copilot_status_summary.md`, `final_cleanup_and_push_report.md`,
  `final_error_fixes_report.md`). Many describe the same subsystems at different dates.
- **Contradiction risk:** multiple "final" reports assert differing states of the same
  bug (language lock, proactive alerts). Treat older `*_v80/v101/v102` and superseded
  `final_*` reports as **Possibly stale**.

**Low-token strategy (do not load the vault blindly):**
- Maintain one dense entrypoint, `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`
  (< ~1.5k tokens), loaded at session start.
- Keep topic Maps-of-Content (architecture, language, planner, tests) that **link** to
  originals rather than copying them.
- Never rewrite/delete originals; mark superseded ones `Possibly stale` in the MoC only.

**Generated files created by this task (see §11 Phase 1 output):**
`00_INDEX`, `01_PROJECT_CONTEXT`, `02_ARCHITECTURE_MAP` (existing), `03_FAILURE_TRANSCRIPTS`,
`04_LANGUAGE_AND_UX_ISSUES`, `05_AI_PLANNER_AND_TOOL_ROUTING`, `06_MODEL_RUNTIME_NOTES`,
`07_TEST_STRATEGY`, `08_OPEN_GAPS_AND_DECISIONS` (existing), `09_CLAUDE_COMPACT_CONTEXT`.

---

## 5. Intent routing gaps

| Missing / weak intent | Status | Needed behavior |
|---|---|---|
| `random_finding_sample` | missing | pick 1 (or N) HIGH/severity finding by sample, not top-N |
| `next_unshown_finding` | missing | pick a finding not in `last_shown_items` |
| `followup_another_one` ("başqa biri") | missing | same task as before, different item |
| `single_finding_step_by_step_remediation` | weak | limit=1 + real multi-step teaching |
| `translate_previous_answer` / `rerender_previous_answer` | missing | re-render last answer in selected language |
| `language_complaint` | partial | exists in `language_understanding` but leaks English |
| `complaint_about_wrong_answer` | partial | maps to canned repair (ASCII-AZ) |
| `limit_correction` (negation "vermə/yox") | missing | override previous limit, honor negation |
| `selection_mode_random` / `selection_mode_next` | missing | carried through plan + session |
| `teaching_request` (generic, not just private_key) | weak | type-aware teaching |

Root enablers required: negation-aware limit parsing, a `selection_mode` field on the
plan and session, and an unshown-pool in session memory.

---

## 6. AI planner design (recommended)

**Principle:** AI decides *what to do*; backend decides *how to execute*; deterministic
renderers produce common outputs; AI renders only when no deterministic renderer fits.

Trigger the planner for **ambiguous/compound/follow-up** cases (not for unambiguous
single-turn greeting/count/list). Planner returns **structured JSON only** (never prose,
never a final answer, never a tool it invents):

```json
{
  "intent": "single_finding_step_by_step_remediation",
  "severity": "HIGH",
  "limit": 1,
  "selection_mode": "random_or_next_unshown",
  "avoid_ids": ["<previously shown ids>"],
  "needs_dspm_evidence": true,
  "needs_step_by_step": true,
  "tools": ["get_findings_by_severity"],
  "renderer": "step_by_step_remediation",
  "response_language": "az",
  "confidence": 0.0
}
```

Rules:
- `tools` must be a subset of an **allowlisted registry** (see §7). Anything else → reject.
- If `confidence` < threshold → ask one clarifying question (in selected language), do not guess.
- Planner output passes a **retrieval gate**: if `needs_dspm_evidence` is false, no tool runs.
- Final answer is produced by a deterministic renderer when `renderer` is known; otherwise
  by an AI final-render step constrained to the retrieved evidence + selected language.

Where the AI must **not** act: executing shell/git/files/browser/MCP, inventing findings,
choosing tools outside the registry, or emitting the final answer without evidence for
DSPM tasks.

---

## 7. Tool / function registry analysis

**Present** (`service.TOOL_REGISTRY`, `service.py:75`): `get_executive_dashboard`,
`get_scan_history`, `get_scan_report`, `search_findings`, `get_findings_by_severity`,
`get_high_risk_assets`, `explain_risk_for_asset`, `get_recent_alerts`,
`search_audit_events`, `generate_remediation_summary`, `get_finding_detail`,
`compare_scans`, `get_finding_history`, `get_remediation_status`,
`get_severity_distribution`, `get_compliance_mapping`, `get_posture_score`,
`get_compliance_report`, `get_trend_analysis`. Structured (no-LLM):
`count_findings`, `filter_findings`, `compare_findings`, `proactive_alert_summary`.

**Missing** (needed to fix the transcript):

| Function | Purpose |
|---|---|
| `get_findings_by_severity(..., selection_mode, exclude_ids)` | random / next-unshown / representative selection (today it is top-N only, `tools.py:331`) |
| `get_next_unshown_finding(severity, shown_ids)` | pick a finding not already shown |
| `render_step_by_step_remediation(item, lang)` | true multi-step, type-aware teaching |
| `rerender_previous_answer_in_language(payload, lang)` | faithful re-render of last answer |
| `classify_followup_context(message, session)` | resolve "another/next/that one" |
| `validate_response_language(text, lang)` | terminal hard gate for selected language |

Security constraint: the registry is the **only** thing the planner may call; it contains
no shell/file/network-exec primitives.

---

## 8. Session memory gaps

Present (`session_context.py:267–300`): `last_intent`, `last_language` family,
`selected_language`, `response_language`, `last_scan_id`, `last_result_type`,
`last_requested_limit`, `last_total_count`, `last_shown_items`, `last_item`,
`last_answer_summary` (truncated 500), `last_recommended_actions`.

Missing / recommended:

| Field | Why |
|---|---|
| `last_requested_severity` | explicit, not inferred from result_type |
| `last_selection_mode` | remember random / next / top |
| `last_unshown_pool_ids` | enables "başqa biri" (another one) |
| `avoided_item_ids` | don't repeat already-shown items |
| `last_answer_structured_payload` | faithful previous-answer re-render |
| `last_answer_text` (full, sanitized) | translate-previous-answer |
| `last_user_correction` | honor "10 vermə", "1 ədəd" |
| `last_failed_route` | avoid repeating a wrong route |
| `last_task_type` | compound follow-ups ("nələr etməliyəm" after a list) |

---

## 9. Language enforcement gaps

Problems: (a) hardcoded ASCII-Azerbaijani in `service._complaint_repair_answer()`
(`service.py:150`) and `_contract_answer_for_non_dspm()`; (b) LLM/provider paths emit
English; (c) `translator` only fixes AZ on best-effort and its double-failure fallback
adds a dashboard prefix (`translator.py:262`); (d) **no terminal validator** that enforces
"if `selected_language == az`, final prose must be AZ".

Concrete solution:
1. Author all canned/repair text in **proper Azerbaijani** (with diacritics), never ASCII.
2. Add `validate_response_language(text, lang)` as the **last** step before returning; if it
   detects English prose (beyond allowed technical tokens: filenames, field names, severity
   labels, acronyms, quoted evidence), re-render deterministically or re-translate once.
3. Make the language lock from the UI selector authoritative end-to-end (it already resolves
   in `_resolve_selected_language`, `service.py:428` — enforce it at output, not just input).

---

## 10. Remediation / teaching gaps

Today: one generic "rotate exposed secrets" line for every finding. Wrong for findings with
no secret (e.g. `_manifest.json` with `ml_finance_context` / `payroll_context` → nothing to
rotate). Proposed **type → action** mapping:

| Detected type | Primary action |
|---|---|
| `private_key`, `api_key`, `jwt`, `password`, `connection_string` | **rotate/revoke** + restrict access + re-scan |
| `email`, `phone_number` | mask/minimize + access review (usually no rotation) |
| `credit_card`, `iban` | tokenize/mask + PCI scope review + access control |
| `confidential_keyword` | classification + access control + DLP |
| `ml_finance_context`, `ml_hr_context`, `payroll_context` | **access review + masking + governance**, NOT rotation |

Step-by-step teaching template (10 steps): summary → why it matters → immediate containment
→ verify exposure → access review → rotate/revoke (only if secret type) → remove/mask data
→ re-scan → prevention → checklist. Renderer must branch on detected type, in selected language.

---

## 11. Proposed phased fix plan

- **Phase 1 — Analysis/report only (this document).** No code changes.
- **Phase 2 — Intent/router/session.** Add negation-aware limit parsing; add
  `random`/`next_unshown`/`another`/`limit_correction`/`translate_previous_answer` intents;
  extend session schema (§8). Split greeting vs status in both `intent_router` and the
  contract answer table.
- **Phase 3 — AI planner as structured decision-maker.** Route ambiguous/compound/follow-up
  to the LLM planner; enforce JSON schema (§6); stop overwriting planner output with heuristics
  for these cases; keep unambiguous single-turn deterministic.
- **Phase 4 — Tool registry.** Add `selection_mode`/`exclude_ids` to selection tools,
  `get_next_unshown_finding`, `render_step_by_step_remediation`, `rerender_previous_answer`.
- **Phase 5 — Language enforcement.** Fix ASCII-AZ text; add terminal `validate_response_language`;
  make UI language lock authoritative at output.
- **Phase 6 — Tests.** Regression tests for the whole transcript (§12).
- **Phase 7 — Performance.** Keep obvious routes deterministic; only ambiguous/compound go to
  the planner; cache provider health; short prompts.

---

## 12. Test strategy (assert-driven, mock the provider)

For each transcript line, assert intent + limit + selection_mode + language + shape:

| Input | Intent | limit | mode | Assertions |
|---|---|---|---|---|
| `salam` | greeting | – | – | AZ greeting text (NOT "Yaxşıyam") |
| `necəsən` | small_talk_status | – | – | AZ status text |
| `random high alert çıxart və … step by step` | single+remediation | 1 | random | 1 item, multi-step, AZ |
| `10 ədəd high vermə e random 1 ədəd …` | limit_correction | 1 | random | limit=1 (negation honored) |
| `1 ədəd random` | random_finding_sample | 1 | random | 1 item, NOT a count |
| `deyirəm ki 1 ədəd high alert üçün nə etməliyəm …` | single+remediation | 1 | – | multi-step, AZ |
| `başqa biri üçün yəni` | followup_another_one | 1 | next_unshown | different item id, AZ |
| `azərbaycan dili seçənəyi var niyə ingilis…` | language_complaint | – | – | AZ, apology + lock |
| `Az əvvəl verdiyin cavabı azərbaycan dilində ver` | rerender_previous_answer | – | – | previous payload re-rendered in AZ |

Cross-cutting asserts: no English paragraph when `selected_language==az`; no ASCII-AZ tokens
(`Secilmis`, `istifade`, `esasen`, `gore`, `eded`, `tapinti`) in prose; deterministic routes
`provider_call_count==0`; DSPM routes cite a scan_id.

---

## 13. Risks and constraints

- Do not expose or add shell/git/file/browser/MCP/code-exec tools to the runtime user or planner.
- Planner may only choose from the allowlisted registry; reject anything else.
- AI must not hallucinate findings; DSPM answers must be evidence-backed.
- Do not make every message slow — reserve the LLM planner for ambiguous/compound cases.
- Do not break working deterministic dashboard routes (count/list/posture/compare).
- Preserve the UI language lock; never override it heuristically.

---

## 14. Final recommendation

1. **Fix first (cheap, high impact):** greeting-vs-status split (§2.1), negation-aware limit
   parser (§2.3), and the terminal language validator (§9). These three alone remove the most
   visible failures.
2. **Keep deterministic:** greeting, status, capability, unsupported-language, severity count,
   simple list, posture score, compare — unambiguous single-turn.
3. **Move to AI planner:** random/single/next/another selection, limit-correction with negation,
   compound "list + step-by-step", and translate/re-render-previous-answer.
4. **Defer:** full RAG, multi-tenant tuning, Russian parity — after the transcript passes.

---

## Answers to the 12 specific questions

1. **Why 10 for "random 1"?** `requested_limit()` matches the first `\d+ eded` = "10 eded"
   (`planner.py:138`), and default list limit is `limit or 5→10`; "random"/"1 ədəd"/"vermə"
   carry no weight.
2. **Why did "1 ədəd random" become a count?** "eded" is in `count_terms` (`planner.py:355`);
   with severity=HIGH inherited from session, `severity_count_request` fires (`planner.py:359`).
3. **Why did "başqa biri" fail?** No `another`/`next-unshown` intent and no unshown-pool/avoided-ids
   in session memory — a *different* item is unrepresentable.
4. **Why English under AZ lock?** ASCII-AZ hardcoded in repair/contract answers, LLM/provider
   English paths, and **no terminal language gate**; translator only best-effort fixes AZ.
5. **Why did translate-previous return canned repair?** No `rerender_previous_answer` intent;
   nearest maps to `complaint_or_misunderstanding` (`language.py:678`); session stores only a
   truncated `last_answer_summary`, not the structured payload.
6. **Are deterministic routes over-blocking AI?** Yes — three deterministic classifiers run
   before/around the planner and short-circuit; `_HEURISTIC_TRUSTED_TASKS` + `_coerce_plan`
   overwrite most LLM decisions.
7. **Where should AI be used?** Ambiguous/compound/follow-up planning (structured JSON), tool
   selection from the registry, and constrained final rendering when no deterministic renderer fits.
8. **Where should AI NOT be used?** Executing actions, inventing findings, unambiguous single-turn
   replies, and any tool outside the allowlist.
9. **Missing tools?** selection_mode/exclude_ids selection, `get_next_unshown_finding`,
   `render_step_by_step_remediation`, `rerender_previous_answer`, `validate_response_language`,
   `classify_followup_context`.
10. **Missing session fields?** `last_requested_severity`, `last_selection_mode`,
    `last_unshown_pool_ids`, `avoided_item_ids`, `last_answer_structured_payload`,
    `last_answer_text`, `last_user_correction`, `last_failed_route`, `last_task_type`.
11. **Fast + AI understanding?** Deterministic for obvious single-turn; LLM planner only for
    ambiguous/compound; cache provider health; short JSON-only planning prompt; deterministic renderers.
12. **Next implementation prompt should include:** the greeting/status split, negation-aware
    limit parser, `selection_mode` on plan+session, the unshown-pool, the four missing tools,
    the terminal language validator, and the transcript regression tests — phased per §11,
    with explicit "do not touch main / no push / no code-exec tools" guardrails.

---

*No code was modified. No commit or push was performed. main was not touched.*
