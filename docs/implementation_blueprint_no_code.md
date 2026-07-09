# DSPM Copilot — Implementation Blueprint (NO CODE)

**Type:** Analysis + blueprint only. NO application code was modified.
**Date:** 2026-07-02 · **Branch:** copilotv2 (main untouched) · **Model:** Claude Opus 4.8
**Project:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`
**Vault:** project folder itself (`.obsidian/` at root)

> This blueprint tells the *next* prompts exactly what to change, where, and how to test.
> It contains no patches. Every root cause cites a real file/function/line.

---

## 1. Executive summary

The Copilot fails not because the model is weak but because a **thick deterministic
layer answers first and replaces the AI planner**. Three deterministic classifiers run
before/around the planner — `intent_router.route_message()` (the "contract route"),
`az_canned.get_canned_response()`, and `planner.heuristic_plan()` — and each can
short-circuit and return a final answer. The LLM planner is gated behind
`_HEURISTIC_TRUSTED_TASKS` and its output is overwritten by `_coerce_plan()`.

Consequences (all reproduced from the transcript):
- **Over-blocking:** compound/follow-up/selection intents never reach reasoning.
- **Limit parser:** first-match `\d+ eded` wins, negation ignored → "10 vermə 1 ver" shows 10.
- **"ədəd" = count:** "1 ədəd random" becomes a severity-count query.
- **No random/next/another selection:** `get_findings_by_severity` is top-N only.
- **Generic remediation:** one static "rotate secrets" line for every finding type.
- **Language not enforced:** English + ASCII-Azerbaijani leak; no terminal language gate.
- **No previous-answer re-render:** maps to a complaint/canned repair instead.
- **Greeting≡status:** `salam` and `necəsən` collapse to one intent and one (wrong) reply.
- **Weak session memory:** no selection_mode, unshown-pool, avoided-ids, or structured payload.

Target: keep deterministic routes only for **unambiguous single-turn** cases; route
ambiguous/compound/follow-up/selection/translate cases to an **AI planner that emits
structured JSON**, executed by the backend against an **allowlisted tool registry**,
rendered by deterministic renderers, and gated by a **terminal language validator**.

---

## 2. Current architecture map (as-built)

```
Frontend (chat + language selector)
 → POST /api/v1/copilot/chat                         backend/app.py
 → service.handle_chat()                             service.py:1808
    ├─ validate_input()                              guardrails.py
    ├─ analyze_message()                             language.py
    ├─ understand_message()                          language_understanding.py
    ├─ load_session_context()                        session_context.py
    ├─ resolve target_language                       service.py:1836
    ├─ route_message()                               intent_router.py:110  → IntentRoute
    ├─ _handle_contract_route()  ← ANSWERS & RETURNS service.py:1017 / called 1850
    ├─ get_canned_response()     ← ANSWERS & RETURNS az_canned.py (only if contract==None)
    ├─ plan_request()                                planner.py:774
    │    ├─ heuristic_plan()  (trusted)              planner.py:337
    │    └─ call_ollama()     (skipped for trusted)  planner.py:792
    ├─ execute: workflow / functional / severity / list / selected-item / general
    ├─ _finalize_visible_answer() → translate        translator.py
    ├─ validate_output()                             guardrails.py
    ├─ save_session_context() / memory / audit
 → ChatResponse
```

**Layers that run before the AI planner:** `route_message`+`_handle_contract_route`, then
`get_canned_response`. **What short-circuits:** contract route for greeting/capability/
complaint/correction/count/filter/compare/posture/proactive/arithmetic; canned for
small-talk. **What calls the LLM planner:** only `plan_request` when task ∉
`_HEURISTIC_TRUSTED_TASKS` (`planner.py:735`) and message isn't a known-simple phrase.
**What overwrites LLM output:** `_coerce_plan()` (`planner.py:648–732`). **Selected
language:** `_resolve_selected_language`/`_resolve_answer_language` (`service.py:428/438`).
**Tools:** `TOOL_REGISTRY` (`service.py:75`) + `structured_queries.py`. **Remediation
render:** `skill_renderers.py` + inline `_render_contract_list` (`service.py:843`).
**Session store:** `session_context.build_context` (`session_context.py:249`). **Final
language validation:** partial (`clean_language_boilerplate`, translator best-effort) —
**no hard terminal gate**. **English/ASCII-AZ leaks:** `_complaint_repair_answer`
(`service.py:150`), `_safe_az_translation_fallback` (`translator.py:262`), provider paths.

---

## 3. Failure → root-cause mapping

| Failure | Actual | Expected | Root cause (file:line) | Affected files | Fix phase |
|---|---|---|---|---|---|
| `salam` → status answer | "Yaxşıyam, sağ ol…" | AZ greeting | greeting≡status `intent_router.py:135`; wrong text `service.py:757` | intent_router, service, az_canned | P2 |
| `necəsən` → same as salam | status text (ok) but shares greeting fold | distinct status | same fold | intent_router, service | P2 |
| random high alert → 10 findings | 10 + 1 tip | 1 + multi-step | list limit `or 5`→10; static tip `service.py:843` | planner, service, skill_renderers | P3/P4/P6 |
| `10 vermə … 1 ver` → still 10 | 10 | 1 (negation) | first-match `\d+ eded` `planner.py:138`; no negation | planner | P3 |
| `1 ədəd random` → count | HIGH count | 1 random finding | "eded"∈count_terms `planner.py:355` | planner | P3/P5 |
| `başqa biri üçün` → fails | count/English | different finding | no another/next intent; no unshown-pool | planner, session_context, tools | P5 |
| step-by-step → one line | generic tip | type-aware steps | static remediation string | skill_renderers | P6 |
| AZ selected → English out | English/ASCII-AZ | AZ prose | no terminal gate; ASCII-AZ hardcoded `service.py:150` | service, translator, guardrails | P7 |
| `Az əvvəlki cavabı AZ ver` → repair | canned repair | re-render prev in AZ | no rerender intent; only `last_answer_summary` | planner, session_context, service | P7 |
| `5+5` → dashboard-style | **FIXED** (returns `10`) | `10`, no prefix | fixed in commit 2229d82 (simple_arithmetic) | intent_router, service | done |

---

## 4. Desired architecture (target)

```
User message
 → selected-language resolve + normalization
 → cheap deterministic checks (obvious single-turn only)
 → AI planner (ambiguous / compound / follow-up / random / correction / translate / teach)
 → structured JSON plan ONLY
 → retrieval gate (needs_dspm_evidence?)
 → backend executes ALLOWLISTED tools/functions
 → deterministic renderer if available
 → AI final renderer only when no deterministic renderer fits
 → terminal language validator/polisher
 → session memory + audit update
```

AI decides *what to run*; backend executes; renderers control output. AI never executes
actions, never chooses non-allowlisted tools, never hallucinates findings, never emits the
final DSPM answer without evidence.

---

## 5. What should remain deterministic (fast, no LLM)

greeting · status · capability · simple arithmetic (done) · severity count · posture score ·
simple severity list · simple scan compare · unsupported-language · basic correction ·
proactive alert summary. These are unambiguous single-turn; `provider_call_count==0`.

---

## 6. What should go to the AI planner

random 1 finding · next-unshown finding · "başqa biri" (another) · "10 vermə 1 ver"
(limit correction w/ negation) · compound "list + remediation + teaching" ·
translate/re-render previous answer · ambiguous follow-up ("indi?", "o birini") ·
complaint-with-context · multi-step remediation request. These need context reasoning.

---

## 7. Proposed AI planner schema

```json
{
  "intent": "single_finding_step_by_step_remediation",
  "confidence": 0.0,
  "language": "az",
  "response_language": "az",
  "severity": "HIGH",
  "limit": 1,
  "selection_mode": "random | next_unshown | top | representative | explicit",
  "exclude_ids": ["<ids already shown>"],
  "needs_dspm_evidence": true,
  "needs_step_by_step": true,
  "needs_previous_answer": false,
  "allowed_tools": ["get_findings_by_severity"],
  "renderer": "step_by_step_remediation",
  "provider_final_allowed": false,
  "clarifying_question": null
}
```

**Validation rules:** `allowed_tools` ⊆ registry (§8) else reject the plan; unknown intent →
fallback heuristic; `confidence` < threshold → return `clarifying_question` in
`response_language`; planner never returns final prose; `needs_dspm_evidence=false` →
retrieval gate blocks all tool calls; `provider_final_allowed` only true when no
deterministic renderer exists.

---

## 8. Tool/function gaps

| Function | Purpose | Inputs | Outputs | Target file | Tests |
|---|---|---|---|---|---|
| `get_findings_by_severity(selection_mode, exclude_ids)` | extend today's top-N (`tools.py:322`) | severity, limit, mode, exclude_ids | findings payload | tools.py | mode=random≠top; exclude works |
| `get_random_findings_by_severity` | sample N (thin wrapper) | severity, n, exclude_ids | findings | tools.py | deterministic-seedable in tests |
| `get_next_unshown_finding` | pick 1 not in shown_ids | severity, shown_ids | 1 finding | tools.py | never repeats shown id |
| `render_step_by_step_remediation` | type-aware multi-step (AZ/EN/RU) | item, lang | steps text | skill_renderers.py | secret→rotate; context→review |
| `rerender_previous_answer_in_language` | faithful re-render | structured_payload, lang | text | skill_renderers.py/service | uses payload not summary |
| `classify_followup_context` | resolve another/next/that | message, session | resolution dict | planner/new module | "başqa biri"→next_unshown |
| `validate_response_language` | terminal hard gate | text, lang | ok/violations | guardrails.py | AZ prose passes; EN prose fails |
| `parse_limit_with_negation` | negation-aware limit | message, session | limit, corrected? | planner.py | "10 vermə 1 ver"→1 |

Security: registry is the ONLY callable surface for the planner; it contains no
shell/file/network-exec primitives.

---

## 9. Session memory blueprint

Present (`session_context.py:267–300`): last_intent, language family, selected_language,
response_language, last_scan_id, last_result_type, last_requested_limit, last_total_count,
last_shown_items, last_item, last_answer_summary (truncated 500), last_recommended_actions.

Add:

| Field | Helps with |
|---|---|
| `last_requested_severity` | explicit severity for follow-ups (not inferred) |
| `last_selection_mode` | remember random/next/top across turns |
| `last_unshown_pool_ids` | enables "başqa biri" (another) |
| `avoided_item_ids` | never repeat shown items |
| `last_task_type` | compound follow-up ("nələr etməliyəm" after list) |
| `last_answer_structured_payload` | faithful previous-answer re-render |
| `last_answer_text` (full, sanitized) | translate-previous-answer |
| `last_user_correction` | honor "10 vermə", "1 ədəd" |
| `last_failed_route` | avoid repeating a wrong route |

Constraint: store only sanitized/masked payloads (reuse `sanitize_text`, mask secrets).

---

## 10. Language enforcement blueprint

1. UI selected language is **authoritative** end-to-end (input already resolves it;
   enforce at OUTPUT too).
2. Deterministic renderers must cover AZ/EN/RU for every route.
3. Provider prompts must lock the language (system message + retry).
4. **Terminal `validate_response_language(text, lang)`** as the final step: if AZ selected
   and prose contains English sentences (beyond allowed technical tokens: filenames, field
   names, severity labels, acronyms, quoted evidence) → re-render deterministically or
   re-translate once, else fall back to a proper-AZ canned message.
5. ASCII-Azerbaijani polish: rewrite hardcoded ASCII-AZ (`service.py:150`,
   `translator.py`) into proper diacritics; add a polish pass.
6. Previous-answer re-render must respect selected language.
7. All fallback/error messages must be in the selected language.

---

## 11. Remediation / teaching blueprint

Replace the single static line with a **type-aware** renderer. Detected-type → action:

| Type | Primary action |
|---|---|
| private_key, api_key, jwt, password, connection_string | **rotate/revoke** + restrict access + re-scan |
| email, phone_number | mask/minimize + access review (no rotation) |
| credit_card, iban | tokenize/mask + PCI scope review + access control |
| confidential_keyword | classification + access control + DLP |
| ml_finance_context, ml_hr_context, payroll_context | **access review + masking + governance** (NOT rotation) |

10-step teaching template: summary → why it matters → immediate containment → verify
exposure → access review → rotate/revoke (only if secret type) → remove/mask → re-scan →
prevention → checklist. Renderer branches on type and language.

---

## 12. Test blueprint (by phase)

Mock the provider. For each: input → expected intent → output shape → provider call →
retrieval → language.

**Transcript regression suite (`tests/test_transcript_regression.py`):**

| Input | Intent | Shape | Provider | Retrieval | Lang |
|---|---|---|---|---|---|
| `salam` | greeting | AZ greeting, not "Yaxşıyam" | 0 | no | az |
| `necəsən` | small_talk_status | AZ status | 0 | no | az |
| `random high alert … step by step` | single+remediation | 1 item, multi-step | planner | yes | az |
| `10 ədəd high vermə … random 1 ədəd …` | limit_correction | limit=1 | planner | yes | az |
| `1 ədəd random` | random_finding_sample | 1 item, not count | planner | yes | az |
| `deyirəm ki 1 ədəd … pillə pillə` | single+remediation | multi-step | planner | yes | az |
| `random 1 ədəd` | random_finding_sample | 1 item | planner | yes | az |
| `başqa biri üçün yəni` | followup_another_one | different id | planner | yes | az |
| `azərbaycan … niyə ingilis…` | language_complaint | AZ apology+lock | 0 | no | az |
| `Az əvvəl … azərbaycan dilində ver` | rerender_previous_answer | prev payload in AZ | maybe | no | az |
| `5+5` | simple_arithmetic | `10`, no prefix | 0 | no | (locked) |

Cross-cutting: AZ selected → no English paragraph, no ASCII-AZ tokens (`Secilmis`,
`istifade`, `esasen`, `gore`, `eded`, `tapinti`) in prose; deterministic routes
`provider_call_count==0`; DSPM routes cite scan_id.

---

## 13. Prompt splitting plan

| Prompt | Objective | Files likely touched | Tests to add | Risk | Acceptance |
|---|---|---|---|---|---|
| **P2** Greeting/status/simple/general cleanup | split greeting vs status; correct AZ text | intent_router.py, service.py (`_contract_answer_for_non_dspm`), az_canned.py | greeting/status tests | low | `salam`≠`necəsən`, both AZ correct |
| **P3** Limit parser + intent router | negation-aware limit; "ədəd"≠count | planner.py | limit/negation tests | med (regressions) | "10 vermə 1 ver"→1; "1 ədəd random"≠count |
| **P4** AI planner as decision-maker | route ambiguous→LLM JSON; stop overwrite for those | planner.py, service.py | planner-schema tests (mocked) | med-high | plan validated, tools allowlisted |
| **P5** Random/next + session memory | selection_mode, unshown-pool, exclude_ids | tools.py, session_context.py, planner.py | random/next/another tests | med | "başqa biri"→different id |
| **P6** Step-by-step remediation/teaching | type-aware multi-step renderer | skill_renderers.py | remediation-map tests | low | secret→rotate; context→review |
| **P7** Language lock + rerender + validator | terminal validator; prev-answer rerender; ASCII-AZ fix | guardrails.py, service.py, translator.py, session_context.py | language + rerender tests | med | no English under AZ; rerender works |

---

## 14. Risk analysis

- Breaking working deterministic dashboard routes (count/list/posture/compare) → keep them,
  add tests before touching planner.
- Making every message slow → reserve LLM planner for ambiguous/compound only; cache health.
- Giving AI too much power → allowlisted registry; no exec primitives; plan validation.
- Language validator over-blocking technical tokens → maintain an allowed-token list
  (filenames, field names, severity labels, acronyms, quoted evidence).
- Random selection lowering priority signal → default to representative/highest-priority when
  the user doesn't explicitly say "random"; when they do, honor or explain.
- Session storing sensitive data → sanitize+mask before persisting `last_answer_*`.
- Previous-answer storage leaking secrets → store masked structured payload, not raw text.

---

## 15. Final recommended next action

**Prompt 2 can start.** Prerequisites: this blueprint approved; work stays on `copilotv2`;
no push. **Modify first:** `intent_router.py` (greeting/status split) and
`service._contract_answer_for_non_dspm()` (correct AZ greeting text), reconciled with
`az_canned.py`. **Write first:** greeting-vs-status regression tests, then the negation-aware
limit tests (pre-stage P3). Do P2 and P3 before P4 so the planner is added on a corrected
deterministic base.

---

*No application code was modified. No commit or push was performed. main was not touched.*
