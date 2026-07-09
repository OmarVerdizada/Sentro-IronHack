# DSPM Copilot — Conversation Failure Root Cause Report

**Branch:** `copilot-understanding-rebuild`
**Date:** 2026-06-27
**Author:** Claude Opus 4.7 (analysis only — no code changes)
**Constraint:** Local only. Read-only analysis. No GitHub.

---

## 1. Executive Summary

The DSPM Copilot is failing in real conversation because the system is structured as a **single-task heuristic router → tool dispatch → LLM final-answer pipeline**, with three load-bearing weaknesses:

1. **No multi-intent decomposition for natural language.** `RoutePlan` carries a single `task_type`. When a user says "give me last 3 critical alerts and recommend what to do," the planner collapses both intents into one task (most often `critical_finding_remediation`, which is a *single-item* path), so the answer contains one finding instead of three plus recommendations.
2. **Azerbaijani is delegated to the LLM whenever the path is not on the deterministic fast list.** `translate_to_azerbaijani()` falls back to English when quality checks fail, and `generate_general_answer()` / `generate_selected_item_answer()` produce LLM Azerbaijani that is grammatically broken ("Mən başa təsir etdim", "Lütfen", "buraxılıram").
3. **The planner's keyword matchers miss real Azerbaijani phrasing.** `_DSPM_PATTERNS` requires substrings like `"son alert"`, but the user typed `"son 3 alerti"` — the digit between `son` and `alert` breaks the substring check, so `should_use_dspm_tools` is false and the request is routed to a generic LLM chat path with no scan evidence (giving "high-risk alerts" with fabricated IDs).

All other failures (count loss, "and recommendation" collapsing to one item, "bu nə deməkdi" treated as translation, slow latency) are downstream consequences of these three.

The good news: most fixes do not require rewriting the architecture. The skill registry, workflow planner, and deterministic renderers added in the prior phase already cover most of the necessary structure — they simply need (a) Azerbaijani compound-intent regex coverage, (b) a deterministic list+remediation renderer, (c) tighter heuristic routing so AZ "kritik alert" and "kritik tapıntı" reach the deterministic path, and (d) deterministic AZ canned responses for complaint/correction/clarification instead of LLM translation.

---

## 2. Observed Failure Transcript Analysis

| # | User message | Expected behavior | Actual behavior | Root cause | Fix direction |
|---|--------------|-------------------|------------------|------------|----------------|
| 1 | `salam` | AZ small-talk canned response | Correct AZ canned response | None | OK (already deterministic via `az_canned.CANNED`) |
| 2 | `necəsən` | AZ canned response | Correct | None | OK |
| 3 | `nələr edəbilirsən?` | AZ capability list | Correct | None | OK (matches `_CAPABILITY_PATTERNS`) |
| 4 | `mene kritik olan son 3 alerti tapıb nələr etməliyəm de` | List 3 CRITICAL findings + per-item remediation, in AZ | English answer "last three high-risk alerts" with fake IDs | (a) `_DSPM_PATTERNS` lookup for `"son alert"` fails because text is `"son 3 alerti"`. (b) `_TECHNICAL_TERMS` does not contain `"alerti"` (AZ accusative), so `dspm_query` intent is missed. (c) `should_use_dspm_tools=False` → `requires_evidence=False` → `generate_general_answer()` runs in EN. (d) LLM hallucinates "high-risk alerts" because no evidence is fed in. | Add AZ tokenized matchers: `alerti`, `alertin`, `alertlər`, `tapıntı`, `tapıntıları`. Detect compound list+remediation in AZ. Route to `sk_critical_findings_list` → `sk_finding_remediation` workflow. |
| 5 | `no i said give me last 3 critical alert and recommend me what can i do` | List 3 + per-item remediation, EN | Returns 1 finding (HIGH severity, `process_overview_m&a_003.pdf`) | `heuristic_plan()` matches `is_remediation_request=True` (line 266: `"recommend"`) → falls through to `is_details_request and (...)` or `is_remediation_request` branch (line 358) → `task="critical_finding_remediation"`, which is in `SELECTED_ITEM_TASKS` → `_selected_item_tool_result()` resolves a single item via `_resolve_plan_item()`. Limit=3 is dropped because SELECTED_ITEM path doesn't accept a list. | Add compound detection: when both list-like ("give me 3", "give me N alerts") AND remediation ("recommend") appear, classify as `critical_findings_list + per_item_remediation` workflow. |
| 6 | `not 1 alert give me 3 alert and recommendation` | 3 items + remediation | 1 finding again | Same root cause as #5. Also, "not 1" matches `_is_limit_correction()` but `is_remediation_request` still wins ordering in `heuristic_plan()`. The order of elif clauses in `heuristic_plan()` is: comparison → remediation_status → history → compliance → severity_distribution → **remediation** → details → risk → correction. Remediation captures first. | Reorder so that "X alerts and recommendation" with explicit integer X routes to compound workflow before single-item remediation. |
| 7 | `3 alert` | 3 CRITICAL items | Eventually 3 critical findings (correct) but no recommendations | `_is_limit_correction()` (service.py:181) accepts "3 alert" and triggers `follow_up_correction` task → re-renders list. Works as designed but does not auto-attach remediation. | Acceptable. The follow-up should preserve `last_requested_intent` (list+remediation) and re-execute the full workflow, not just the list. |
| 8 | `and recommendation` | Remediation for ALL 3 previously shown items | Remediation for 1 (`database_migration_data_002.json`) | `heuristic_plan()` sees no number → `requested_limit=None` → falls into `is_remediation_request` branch (line 358-367) → `has_previous_list=True` → `task="critical_finding_remediation"` → `_resolve_plan_item()` returns single `current_item` or `last_item`. `last_shown_items` (the 3-item list) is ignored. The single-item path is hard-wired in service.py:1022 `SELECTED_ITEM_TASKS`. | Add a "plural remediation" path: if `last_result_type` is a list and the user says "remediation/recommendation" without naming an item, iterate over `last_shown_items` and emit per-item remediation. New skill: `sk_per_item_remediation`. |
| 9 | `Give it to me together. three alert and recommendation` | All 3 + remediation | 1 finding only | Same as #5 + #6. The phrase "three alert and recommendation" should trigger compound routing. The word "together" is a strong compound signal but isn't matched anywhere. | Add compound triggers: "together", "with", "həm də", "birlikdə", "həmçinin" + integer + ("alert"/"finding") + ("recommendation"/"tövsiyə"). |
| 10 | `hmmm dediklərimi anlamırsan ya eyni anda birdən artıq iş görəbilmirsən?` | Natural AZ apology + offer to retry | `Mən başa təsir etdim. Lütfen tələb etdiyiniz üç qeyd və təklifləri verin.` (broken AZ, mixes Turkish "Lütfen", invents "qeyd") | (a) `_COMPLAINT_PATTERNS` (language.py:369) doesn't match "anlamirsan" + "birden artiq is gorebilmirsen". (b) Falls through to `dspm_query` (because "artiq" / "is" might trip technical terms — actually no) → likely `unclear` → general LLM answer in EN → `translate_to_azerbaijani()` → LLM produces broken AZ → `az_quality_failed()` may have let "Lütfen" slip past blocklist. | (a) Add AZ complaint patterns: "anlamirsan", "anlayabilmirsen", "ede bilmirsen", "gorebilmirsen", "isin gorebilmir". (b) Add deterministic AZ apology template. (c) Tighten `az_quality_failed` blocklist to reject "Lütfen", "buraxılıram", "qeyd" (when not paired with valid context). |
| 11 | `bu nə deməkdi` | "I'm sorry, my previous Azerbaijani was broken — here is what I meant…" (in AZ) | `You're asking for clarification on what "bu nə deməkdi" means...` (LLM treats as translation question, EN response) | (a) `_COMPLAINT_PATTERNS` doesn't include "bu ne demekdi" / "ne demekdi" / "nə yazmısan". (b) `_FOLLOW_UP_PATTERNS` includes "explain this" but not the AZ idiom for "explain your previous message". (c) Intent falls to `unclear` → general LLM → LLM has no clue this refers to its own previous message. | Add AZ patterns: "bu ne demekdi", "ne demekdi", "ne yazmisan", "nə yazmısan", "ne dedin", "ne yazdin" to `_COMPLAINT_PATTERNS`. Route to deterministic complaint-repair handler that says "I apologize for the broken message; let me restate." |
| 12 | `nə yazmısan onu anlamadım` | Natural AZ apology + restate | `Səhv etdim, mesajınızı anlaymadım. Lütfen nə deməkdən danışın, yardım etmək üçün buraxılıram.` (broken AZ) | Same as #10/#11. LLM-generated AZ. "anlaymadım" is a Turkish-flavored typo; "Lütfen" is Turkish; "buraxılıram" is misused (should be "buradayam" / "kömək etməyə hazıram"). | Same fixes as #10. Add deterministic AZ apology + restate template. |

---

## 3. Root Cause Categories

### 3.1 Intent / Routing Failure

| Symptom | Cause | File / Function |
|---|---|---|
| AZ "kritik alert" not recognised as DSPM | `_DSPM_PATTERNS` uses substring match, fails on `"son 3 alerti"` | `backend/copilot/language.py:277-319`, `_contains_phrase` |
| AZ accusative endings missed | `_TECHNICAL_TERMS` has only `alert`/`alerts`, not `alerti`/`alertin`/`alertlər` | `backend/copilot/language.py:252-275` |
| Multi-intent collapses to single task | `RoutePlan.task_type` is a single string; `heuristic_plan` elif-chain picks first match | `backend/copilot/planner.py:47-66, 255-449` |
| Remediation request claims user wants single-item path | `is_remediation_request` (line 266) fires on "recommend"/"remediation"; line 358 branch maps to single-item remediation | `backend/copilot/planner.py:358-379` |

### 3.2 Multi-Intent / Workflow Failure

| Symptom | Cause | File / Function |
|---|---|---|
| List + remediation → only list OR only single remediation | No path in `handle_chat()` to run list and then per-item remediation. `SELECTED_ITEM_TASKS` is single-item-only. | `backend/copilot/service.py:1022-1050` |
| New `plan_workflow()` regex misses AZ compound | `_LIST_CRITICAL_RE` etc. are EN-biased | `backend/copilot/workflow.py:30-78` |
| No "for each shown item" iterator skill | `tools.generate_remediation_summary` works on the whole scan, not per item from a list | `backend/copilot/tools.py` |
| No deterministic list+remediation renderer | Existing `_render_critical_findings` lists items only; no remediation column | `backend/copilot/service.py:430-469` |

### 3.3 Context / Session Failure

| Symptom | Cause | File / Function |
|---|---|---|
| Original requested limit (3) lost across follow-ups | `last_requested_limit` is saved in session context but follow-up handler does not re-use it when routing into remediation | `backend/copilot/session_context.py`, `backend/copilot/planner.py:358+` |
| "and recommendation" defaults to single `current_item` | `_resolve_plan_item()` returns one item; no "all shown items" variant | `backend/copilot/service.py:522-562` |
| Complaint not detected → context not used | `_COMPLAINT_PATTERNS` misses AZ phrasing; planner has no "I'm referring to your previous answer" handler | `backend/copilot/language.py:369-388` |

### 3.4 Alert / Finding Terminology Mismatch

| Symptom | Cause | File / Function |
|---|---|---|
| Fake-looking alert IDs in first answer | LLM had no evidence and was prompted in EN with vague intent; hallucinated IDs | `backend/copilot/service.py:996-1003`, `generate_general_answer` path |
| User says "alert" → system says "findings/files, not alert objects" | The notice fires from `_render_critical_findings` (`uses_findings = result_type endswith _findings`) — correct, but the messaging arrives late and contradicts the user's wording | `backend/copilot/service.py:440-456` |
| `get_recent_alerts` exists but is invoked only when intent=`alert_summary` | `INTENT_TOOL_MAP["alert_summary"]` only triggers when `_heuristic_intent` matches "alert" exactly; AZ word "alerti" fails | `backend/copilot/prompts.py:18-26`, `backend/copilot/service.py:134-148` |

### 3.5 Azerbaijani Language Failure

| Symptom | Cause | File / Function |
|---|---|---|
| `Lütfen` (Turkish) appears in AZ output | `az_quality_failed()` blocklist does not include `lütfen` | `backend/copilot/az_vocabulary.py` (assumed — see file) |
| `Mən başa təsir etdim` (broken) | LLM translation slipped quality gate; retry also broke; fell back accidentally | `backend/copilot/translator.py:168-196` |
| `buraxılıram` (wrong word) | LLM hallucination; no deterministic AZ apology template | `backend/copilot/az_canned.py:19-167` lacks apology pattern |
| `bu nə deməkdi` → treated as translation | Not in `_COMPLAINT_PATTERNS`; routed to general LLM | `backend/copilot/language.py:369-388` |
| AZ output requires EN canonical answer first | `_finalize_visible_answer()` always renders EN canonical and translates — adds latency and breakage risk | `backend/copilot/service.py:819-824` |

### 3.6 Unnecessary LLM Usage

| Symptom | Cause | File / Function |
|---|---|---|
| "kritik alert" goes to LLM general path | Heuristic missed; `requires_evidence=False` | `backend/copilot/planner.py:418-429` (final else) |
| Selected-item EN goes to LLM | `generate_selected_item_answer()` calls Ollama; only AZ takes deterministic path | `backend/copilot/service.py:827-843` |
| AZ "scan summary" goes to LLM `generate_answer` | `scan_summary` task type is in `_HEURISTIC_TRUSTED_TASKS` for planning, but answer generation still uses `execute_tools` → `generate_answer` LLM call | `backend/copilot/service.py:1052-1066` |
| AZ translation adds 1 LLM call after every EN canonical answer | `translate_to_azerbaijani` calls Ollama when deterministic translation misses | `backend/copilot/translator.py:174-191` |

### 3.7 Missing Deterministic Renderers

- No `render_critical_findings_with_remediation(items, scan_id, lang)` for list + per-item remediation.
- No `render_apology(reason, lang)` for "I misunderstood" / "I will retry" / "Sorry, broken Azerbaijani earlier".
- No `render_dashboard()` / `render_scan_history()` / `render_high_risk_assets()` / `render_recent_alerts()` AZ paths beyond what was added in Phase 6 of the prior skill upgrade. Those renderers exist now in `skill_renderers.py` but `service.py` only invokes them in the compound-workflow branch — single-skill requests still go through the LLM path.

### 3.8 Missing Tests

- No test for AZ `"kritik olan son 3 alerti tapıb nələr etməliyəm de"` → routing.
- No test for "list + remediation" combined.
- No test for "and recommendation" follow-up applying to all shown items.
- No test for the broken-AZ phrases as `_COMPLAINT_PATTERNS` triggers.
- No test asserting that AZ requests do not call Ollama beyond at most one translation.

---

## 4. Exact Code Findings

| ID | Severity | File / Function | Problem | Evidence | Recommended Solution |
|---|---|---|---|---|---|
| C-01 | Critical | `backend/copilot/language.py:277-319` `_DSPM_PATTERNS` + `_contains_phrase` | Substring `"son alert"` does not match `"son 3 alerti"` (digit splits substring; AZ accusative `alerti` not in patterns). | `"mene kritik olan son 3 alerti tapib neler etmeliyem de"` does not match any DSPM pattern → `dspm_query` not triggered. | Add token-level matchers per AZ inflection: `alerti`, `alertin`, `alertlər`, `tapıntı*`, `kritik` as standalone token. Add patterns ignoring numbers between qualifier and noun. |
| C-02 | Critical | `backend/copilot/planner.py:358-379` `is_remediation_request` branch | Any message with `"recommend"` routes to `critical_finding_remediation` (single-item) even when an explicit list count is requested. | User: `"give me last 3 critical alert and recommend me"` → resolves to single-item path → 1 finding. | Add precondition: when `requested_limit() >= 2` and `is_remediation_request`, route to new compound task `list_plus_remediation`. |
| C-03 | Critical | `backend/copilot/service.py:1022-1050` `SELECTED_ITEM_TASKS` dispatch | The single-item path silently discards `plan.requested_limit`. | `_selected_item_tool_result` returns exactly one tool result; renderer produces one block. | Add `plan.task_type == "list_plus_remediation"` branch: call `get_findings_by_severity(limit=N)` then `for each item: generate_remediation_summary(item)` and render combined. |
| C-04 | High | `backend/copilot/service.py:522-562` `_resolve_plan_item` | Returns at most one item; no helper to return all `last_shown_items`. | "and recommendation" after a list → single `current_item` → one remediation. | Add `_resolve_plan_items(context, plan) -> list[dict]` returning `last_shown_items` when `target_index` is None and user phrasing is plural. |
| C-05 | High | `backend/copilot/language.py:369-388` `_COMPLAINT_PATTERNS` | Missing AZ phrases: `"bu ne demekdi"`, `"ne demekdi"`, `"ne yazmisan"`, `"anlamirsan"` (alone), `"anlayabilmirsen"` (in current form), `"birden artiq is gorebilmirsen"`, `"eyni anda"`. | User complaints routed to `unclear` → general LLM. | Add these patterns; ensure the corresponding planner branch returns deterministic AZ apology, not LLM. |
| C-06 | High | `backend/copilot/az_canned.py:19-167` `CANNED` | No deterministic AZ entries for: apology, "I misunderstood", "I can handle multi-step", "let me retry", "my previous answer was broken". | "bu nə deməkdi" goes to LLM. | Add 4-6 new CANNED entries covering complaint/correction/clarification with AZ phrasing. |
| C-07 | High | `backend/copilot/translator.py:168-196` `translate_to_azerbaijani` | When `deterministic_az_translation` returns None (most of the time), calls LLM. On quality failure, returns ENGLISH text — user sees EN. | "high-risk alerts" answer in EN: LLM produced AZ that failed `az_quality_failed`; returned English canonical. | Reduce LLM-translation surface by routing AZ requests through AZ-native deterministic renderers (skip EN canonical entirely when target_language="az"). |
| C-08 | High | `backend/copilot/service.py:996-1003` "not requires_evidence" general path | Sends LLM a vague intent + no evidence → hallucinations like "high-risk alerts" with fake IDs. | Failing transcript message #4. | When `metadata.language == "az"`, never enter this path without first running token-level AZ DSPM matchers. |
| C-09 | High | `backend/copilot/service.py:827-843` `generate_selected_item_answer` | Calls Ollama for EN selected-item details when `render_finding_detail` (added in skill_renderers.py) would suffice. | Adds latency; risks hallucination. | Replace the EN call with `render_finding_detail(payload, "en")`; keep LLM as escape hatch only when deterministic returns empty. |
| C-10 | High | `backend/copilot/workflow.py:30-78` Compound regex set | EN-biased; AZ compound triggers limited to "və" + verb. Misses "tapıb", "həm də", "həmçinin", "ilə bərabər", "həm tapıntı həm tövsiyə". | AZ compound requests fall through to single-task path. | Add AZ compound regex set covering `tapıb … de`, `tap … və … de`, `göstər … və … izah et`, `tapıntı … və … tövsiyə`. |
| C-11 | Medium | `backend/copilot/planner.py:130-149` `requested_limit` | Limit captured only from current message. Follow-up `"and recommendation"` has no number → limit becomes None → falls into single-item path. | Loss of "3" across turns. | Read `session_context.last_requested_limit` as fallback when current message contains no integer but `last_result_type` is a `*_findings` list and message is a follow-up like "and remediation". |
| C-12 | Medium | `backend/copilot/prompts.py:18-26` `INTENT_TOOL_MAP` | `alert_summary` intent → `[get_recent_alerts, get_findings_by_severity]`. `get_recent_alerts` returns alerts; if no alerts exist, falls back to findings via service.py:336-359. Works, but route only fires when intent=`alert_summary`, which requires AZ `alerti` to be classified there — currently it is not. | First-turn AZ "alerti" never reaches `alert_summary` intent. | Extend `_heuristic_intent` matchers to include AZ forms `alerti`, `alertin`, `alertlər`, `xəbərdarlıq*`. |
| C-13 | Medium | `backend/copilot/az_vocabulary.py` `az_quality_failed` | (Inferred from translator.py) blocklist missed `lütfen`, `buraxılıram`, `başa təsir`, `qeyd` (in non-finding context). | Broken AZ slipped through. | Extend blocklist; reject answers containing Turkish-only words. |
| C-14 | Medium | `backend/copilot/service.py:819-824` `_finalize_visible_answer` | Always renders EN canonical, then translates. Two LLM calls (final + translation) for AZ paths even when the renderer is deterministic. | Latency. | When canonical is produced by a deterministic renderer that has an AZ variant, call the renderer with `language="az"` directly. |
| C-15 | Medium | `backend/copilot/service.py:1056-1066` LIST_TASKS render | `_render_critical_findings` writes EN strings into canonical, then translation runs. `deterministic_az_translation` handles the bullet rows but two `replace` cycles happen. | Extra work per AZ list. | Have `_render_critical_findings` accept `language="az"` and emit AZ directly, mirroring `skill_renderers.render_executive_dashboard` pattern. |
| C-16 | Low | `backend/copilot/llm_client.py:23` `num_predict=512` | Sometimes truncates long AZ answers; AZ tends to be 1.2-1.5x EN length. | Tail truncation observed in compound responses. | Make `num_predict` task-dependent (e.g., 256 for selected-item, 768 for list+remediation). |
| C-17 | Low | `backend/copilot/router.py:30-36` `/stream` | Not real streaming; wraps full handle_chat result as one SSE event. | User perceives waiting. | Either remove the endpoint until real streaming exists, or stream renderer output line-by-line. |

---

## 5. Latency Analysis

### Per-request LLM call budget (current vs target)

| Request | Current LLM calls | Target | Cause |
|---|---|---|---|
| `salam` | 0 | 0 | OK via `get_canned_response` |
| `nələr edəbilirsən?` | 0 | 0 | OK via canned |
| `mene kritik olan son 3 alerti tapıb nələr etməliyəm de` | **2** (general_answer + AZ translation) | 0 | Hits LLM general path because AZ matchers miss; should be deterministic list+remediation |
| `give me last 3 critical alert and recommend me` | 1 (LLM for single-item remediation) | 0 | `SELECTED_ITEM_TASKS` calls LLM in EN path |
| `3 alert` follow-up | 0 | 0 | OK via `follow_up_correction` |
| `and recommendation` | 1 (LLM remediation for one item) | 0 | Should be deterministic per-item template |
| `bu nə deməkdi` | 2 (general EN + translate) | 0 | Should be deterministic AZ apology |

### Code paths that call the LLM

| Path | Where | When | Necessary? |
|---|---|---|---|
| `plan_request()` LLM planner | `planner.py:566-594` | Task not in `_HEURISTIC_TRUSTED_TASKS` and message not in `_KNOWN_SIMPLE_MESSAGES` | Often unnecessary — extend heuristic to cover more AZ cases |
| `generate_general_answer()` | `service.py:869-883` | `requires_evidence=False` | Often unnecessary in AZ; canned + clarification cover most |
| `generate_answer()` | `service.py:846-866` | List/general DSPM with evidence | Replace with deterministic renderer for known result types |
| `generate_selected_item_answer()` | `service.py:827-843` | EN single-item explanations | Replace with `render_finding_detail` / `render_finding_risk_explanation` |
| `translate_to_azerbaijani()` | `translator.py:168-196` | After every non-AZ canonical | Eliminate by emitting AZ-native renderer output |
| `_call_ollama_with_language_retry()` (retry) | `service.py:893-909` | After `is_bad_visible_answer` | Doubles latency; reduce by giving the model a better first prompt or by avoiding LLM entirely |

### Other latency contributors

- `OLLAMA_MAX_CONCURRENT=2` semaphore queue when planner + final + translation collide.
- `OLLAMA_TIMEOUT=60s` — a single timeout looks like a hang to the user.
- `num_predict=512` — borderline for compound AZ output; truncation forces retry.
- Cold start of the model — not measured.

### Performance strategy

1. **Greetings/status/capability/count/list** — never call LLM. Already done for some; extend to AZ inflections.
2. **List + remediation** — deterministic per-item template; 0 LLM calls.
3. **Selected item detail (EN)** — replace with `render_finding_detail`.
4. **Compound summarization** — at most 1 LLM call at the very end if a deterministic combiner is not enough.
5. **AZ-native rendering** — avoid the EN canonical + translate two-step.
6. **Per-task token budgets** — small `num_predict` for short answers, larger only for explanations.
7. **Trace `provider_planning_called` + `provider_final_called` + `elapsed_ms`** — already audited; add a metric panel.

---

## 6. DSPM Skill / Tool Access Analysis

| Tool | File / Function | Answers question | LLM-free? | Latest scan? | Count/list/detail? | Multi-step? | Missing |
|---|---|---|---|---|---|---|---|
| `get_executive_dashboard` | `tools.py` | "What's the overall posture?" | Yes (now `render_executive_dashboard` exists) | Yes | All three | Yes | Wire AZ direct path |
| `get_scan_history` | `tools.py` | "List recent scans" | Yes (renderer exists) | Yes | List | Yes | Wire single-skill path |
| `get_scan_report` | `tools.py` | "Latest scan report" | Hybrid | Yes | Detail | Yes | None |
| `search_findings` | `tools.py` | "Find findings matching X" | Hybrid | Yes | List | Yes | Deterministic renderer missing |
| `get_findings_by_severity` | `tools.py` | "Critical/high/medium/low findings" | Yes (`_render_critical_findings`) | Yes | All | Yes | AZ direct emit |
| `get_high_risk_assets` | `tools.py` | "Top risky files" | Yes (renderer exists) | Yes | List | Yes | Wire path |
| `explain_risk_for_asset` | `tools.py` | "Why is X risky?" | Hybrid | Yes | Detail | Yes | Deterministic explanation template |
| `get_recent_alerts` | `tools.py` | "Recent alerts" | Yes (renderer exists) | Yes | List | Yes | Wire path |
| `search_audit_events` | `tools.py` | "Who did X / audit log search" | Hybrid | Yes | List | Yes | Deterministic renderer |
| `generate_remediation_summary` | `tools.py` | "What should I fix?" | Hybrid | Yes | Summary | Yes | **Add per-item variant** |
| `get_finding_detail` | `tools.py` | "Details for finding X" | Yes (now `render_finding_detail`) | Yes | Detail | Yes | Wire EN path |
| `compare_scans` | `tools.py` | "Compare last two scans" | Yes (`_render_scan_comparison`) | Yes | Summary | Yes | None |
| `get_finding_history` | `tools.py` | "Has this finding appeared before?" | Yes | Yes | Detail | Yes | None |
| `get_remediation_status` | `tools.py` | "Is this fixed?" | Yes | Yes | Detail | Yes | None |
| `get_severity_distribution` | `tools.py` | "Severity breakdown" | Yes | Yes | Summary | Yes | None |
| `get_compliance_mapping` | `tools.py` | "Which framework does this hit?" | Yes | Yes | Detail | Yes | None |

### Proposed skill registry additions

| Skill | Purpose | Composition |
|---|---|---|
| `sk_per_item_remediation` | Generate remediation for each item in `last_shown_items` | Iterate over items → for each, call `generate_remediation_summary` with that item context → deterministic template render |
| `sk_list_plus_remediation` | Combined list + per-item remediation in one workflow | `sk_critical_findings_list(limit=N)` → `sk_per_item_remediation(items=output of step 1)` |
| `sk_az_apology` | Deterministic AZ apology, "I misunderstood", "let me retry", "my previous AZ was broken" | Pure canned templates |
| `sk_capability_handler` | Already exists as canned; extend with "I can handle multiple tasks in one message" |
| `sk_alert_count` | Count alerts/findings without listing | Wrap `get_severity_distribution`; render single integer |
| `sk_critical_filter` | Filter any list by severity=CRITICAL | Composable post-filter |
| `sk_sort_by_time` | Sort findings by `last_seen` timestamp | Composable post-sort |

---

## 7. Multi-Skill Workflow Design

### Target architecture (proposed, not implemented)

```python
@dataclass(frozen=True)
class WorkflowStep:
    skill_id: str
    params: dict
    depends_on: int | None
    consumes: Literal["all_results", "single_item", "none"] = "none"

@dataclass(frozen=True)
class WorkflowPlan:
    steps: tuple[WorkflowStep, ...]
    is_compound: bool
    language: str
    requested_limit: int | None
    source_message: str
```

### Required workflow patterns

| User intent | Workflow steps |
|---|---|
| "3 critical alerts and recommendations" | `sk_critical_findings_list(limit=3)` → `sk_per_item_remediation(consumes=all_results)` |
| "Compare scans, then critical filter, sort by time, generate PDF" | `sk_scan_comparison` → `sk_critical_filter(consumes=all_results)` → `sk_sort_by_time(consumes=all_results)` → `sk_report_generation(consumes=all_results)` |
| "Count of critical + dashboard summary" | `sk_severity_distribution` → `sk_executive_dashboard` |
| "List + per-item risk explanation" | `sk_critical_findings_list(limit=N)` → `sk_per_item_risk_explanation(consumes=all_results)` |
| "List + per-item remediation + PDF" | three steps chained |

### Required deterministic renderers

- `render_list_plus_remediation(items, lang)` — list rows + remediation block per item
- `render_list_plus_risk_explanation(items, lang)` — list rows + risk explanation per item
- `render_per_item_remediation(items, lang)` — remediation only, per item
- All renderers must emit AZ directly when `lang=="az"` — no EN→AZ post-translation

### Required executor enhancements

- `_execute_workflow()` already exists. Extend with:
  - `consumes="all_results"` semantics: pass the parent step's full `tool_results` list
  - Per-item iteration helper that loops a skill across a list
  - Combined-answer mode that renders one cohesive block instead of "Part 1 --- Part 2"

### Required planner enhancements

- AZ compound regex set covering: `tapıb…de`, `tap…və…de`, `göstər…və…tövsiyə`, `tövsiyə et`, `nələr etməliyəm`, `nə etməliyəm`, `həm…həm…`
- Honour `requested_limit` across compound steps
- Inherit `requested_limit` from session context when current message is a bare follow-up like "and recommendation"

---

## 8. Azerbaijani Language Repair Plan

### Strategy

1. **AZ-native rendering, not EN-translate.** Every deterministic renderer takes a `language` arg and emits AZ directly. The translator stays for the unavoidable LLM cases (open-ended user questions), not for canned UX strings.

2. **Expand `az_canned.CANNED`** with:
   - Apology: `Üzr istəyirəm, əvvəlki cavabım qarışıq idi. İzah etməyə imkan verin.`
   - I misunderstood: `Sizi səhv başa düşdüm. Düzgün başa düşməyim üçün bir az dəqiqləşdirin.`
   - I can handle multiple tasks: `Bəli, bir mesajda bir neçə işi birlikdə görə bilərəm. Məsələn, 3 kritik tapıntını sadalayıb hər biri üçün tövsiyə verim.`
   - Retry offer: `Yenidən cəhd edim — nə tələb etdiyinizi qısa şəkildə bildirin.`
   - "My previous Azerbaijani was broken": `Əvvəlki cavabımda Azərbaycan dili qırıq idi, üzr istəyirəm. Düzgün şəkildə bir daha cavab verirəm.`

3. **Add `_COMPLAINT_PATTERNS`** for: `"bu ne demekdi"`, `"ne demekdi"`, `"ne yazmisan"`, `"anlamirsan"`, `"anlayabilmirsen"`, `"ede bilmirsen"`, `"gorebilmirsen"`, `"is gorebilmirsen"`, `"eyni anda"`, `"birden artiq"`.

4. **Add AZ blocklist** (in `az_vocabulary.py`):
   - Turkish-only: `lütfen`, `buraxılıram`, `cevaplayarak`, `cevap veririm` (when not in `cavab verirəm` form)
   - Broken AZ: `başa təsir etdim`, `tələb etdiyiniz üç qeyd`, `nə deməkdən danışın`, `yardım etmək üçün buraxılıram`
   - When detected, fall back to deterministic apology rather than show broken text.

5. **Treat ambiguous AZ short phrases as conversation-context clarification** when `len(history) > 0` and `last_assistant_answer` exists. "bu nə deməkdi" + history → `_clarification_about_previous_answer` template.

6. **Skip the EN canonical step entirely** for: small talk, capability help, clarification, AZ apology, deterministic list/dashboard/severity renderers. The translator becomes an exception, not the rule.

---

## 9. Test Plan

Add a new file `tests/test_conversation_failure_repro.py` covering exactly the failing transcript.

| Test name | Purpose | Assertions |
|---|---|---|
| `test_az_kritik_3_alert_compound_routes_to_list_plus_remediation` | The exact AZ message routes to compound workflow | `task_type` is `list_plus_remediation` or workflow has both list + remediation steps; `requested_limit=3`; `language=="az"` |
| `test_az_kritik_3_alert_returns_three_items` | The answer contains 3 findings | Answer matches `r"(?:^|\n)\s*3\.\s+"` ; `len(last_shown_items) == 3` |
| `test_az_kritik_3_alert_returns_three_remediations` | Each of 3 items has a remediation block | Three "Tövsiyə" / "Recommended" blocks |
| `test_en_three_alerts_and_recommendation_returns_three_items` | EN compound also works | Same assertions in EN |
| `test_followup_and_recommendation_applies_to_all_shown_items` | After a 3-item list, "and recommendation" produces 3 remediations | Length 3, not 1 |
| `test_complaint_az_phrases_route_to_apology` | "bu nə deməkdi", "nə yazmısan", "anlamırsan" route to deterministic apology | Answer contains "üzr istəyirəm" template; no Ollama call |
| `test_complaint_does_not_use_llm` | Complaint path is purely canned | `provider_final_called=False` |
| `test_az_apology_never_contains_blocklist_words` | Output has no `lütfen`, `buraxılıram` | Assertion on response text |
| `test_az_first_dspm_request_does_not_use_llm_general_path` | AZ DSPM request never hits `generate_general_answer` | `final_answer_mode != "llm_explanation"` |
| `test_short_phrase_clarification_uses_history_context` | "bu nə deməkdi" with non-empty history treats as complaint, not translation | Routed to `complaint_or_misunderstanding` |
| `test_simple_alert_count_zero_llm_calls` | "How many critical alerts?" answers via skill | 0 LLM calls |
| `test_critical_list_zero_llm_calls` | "Show critical findings" answers via skill | 0 LLM calls |
| `test_list_plus_remediation_at_most_one_llm_call` | Compound list+remediation costs at most one LLM call | Asserts call count |
| `test_audit_log_contains_provider_call_counts` | `audit.log_interaction` records both planning and final flags | Inspect audit JSONL |
| `test_requested_limit_preserved_across_followup` | After "give me 3", "and recommendation" still has limit=3 | `last_requested_limit=3` is honoured |
| `test_az_translation_quality_filter_rejects_lutfen` | Output containing "Lütfen" is rejected | Falls back to canned AZ apology |

No real Ollama is required for any of these tests — they should mock the LLM and assert routing + render output.

---

## 10. Priority Implementation Plan

### Priority 1 — Stop wrong answers (Critical)

| # | Action | Files |
|---|---|---|
| P1.1 | Add AZ token-level DSPM matchers (`alerti`, `alertin`, `alertlər`, `tapıntı*`, `kritik` token, "kritik X alert" handling) | `language.py:252-319`, `language.py:530-557` |
| P1.2 | Add `list_plus_remediation` task type and routing in `heuristic_plan()` (count + remediation in one message) | `planner.py:14-44, 255-449` |
| P1.3 | Add `sk_per_item_remediation` skill and `sk_list_plus_remediation` workflow | `skill_registry.py`, new `workflow.py` patterns |
| P1.4 | Add `render_list_plus_remediation(items, lang)` deterministic renderer | new `skill_renderers.py` function |
| P1.5 | Wire compound dispatch path in `handle_chat()` for `list_plus_remediation` | `service.py` |
| P1.6 | "and recommendation" follow-up resolver returns all shown items, not one | `service.py:_resolve_plan_item`, new `_resolve_plan_items` |
| P1.7 | Add complaint patterns and deterministic AZ apology | `language.py:_COMPLAINT_PATTERNS`, `az_canned.CANNED` |
| P1.8 | Add tests from §9 priority 1 rows | new `tests/test_conversation_failure_repro.py` |

### Priority 2 — Stop slow unnecessary LLM calls

| # | Action | Files |
|---|---|---|
| P2.1 | Replace EN selected-item LLM with `render_finding_detail` / `render_finding_risk_explanation` / `render_finding_remediation` | `service.py:827-843` |
| P2.2 | Replace EN scan summary LLM with `render_executive_dashboard` | `service.py:1052-1066` |
| P2.3 | AZ-native rendering — skip `_finalize_visible_answer` translator when renderer emits AZ directly | `service.py:819-824` |
| P2.4 | Cache `get_executive_dashboard` and `get_severity_distribution` for short TTL per scan_id (memory-only) | `tools.py` |
| P2.5 | Reduce `num_predict` to 256 for selected-item, 768 for compound | `llm_client.py:20-24` |

### Priority 3 — Add multi-skill workflows

| # | Action | Files |
|---|---|---|
| P3.1 | Add AZ compound regex set to `workflow.py` | `workflow.py:30-78` |
| P3.2 | Add `consumes="all_results"` semantics to `WorkflowStep` and executor | `workflow.py`, `workflow_executor.py` |
| P3.3 | Add `sk_critical_filter`, `sk_sort_by_time` | `skill_registry.py` |
| P3.4 | Add "compare + filter + sort + report" pattern | `workflow.py` |

### Priority 4 — Fix Azerbaijani UX

| # | Action | Files |
|---|---|---|
| P4.1 | Add CANNED entries: apology, "I misunderstood", "I can multi-task", "retry", "previous AZ was broken" | `az_canned.py` |
| P4.2 | Extend `az_quality_failed` blocklist | `az_vocabulary.py` |
| P4.3 | "bu nə deməkdi"-style messages route to clarification-about-previous-answer | `planner.py` + new handler in `service.py` |
| P4.4 | All deterministic renderers accept and emit `lang="az"` directly | `skill_renderers.py`, `service.py:_render_*` |
| P4.5 | Test that no AZ DSPM request triggers two-LLM-call path | new test |

### Priority 5 — Add tests / observability

| # | Action | Files |
|---|---|---|
| P5.1 | Add tests from §9 | `tests/test_conversation_failure_repro.py` |
| P5.2 | Add `provider_call_count`, `provider_final_called`, `final_answer_mode` to audit JSONL | `audit.py` |
| P5.3 | Add `elapsed_ms_breakdown` for planner / executor / translator | `audit.py`, `service.py` |
| P5.4 | Add unit tests for the AZ blocklist | `test_az_quality.py` |

---

## 11. Final Recommendation

The most impactful single change is **Priority 1.2 + 1.3 + 1.4 + 1.5 together**: introduce a `list_plus_remediation` task and a deterministic renderer that emits "list row + remediation block" per item, in both EN and AZ.

This single change fixes failure rows #4, #5, #6, #9, eliminates two unnecessary LLM calls per compound request, and removes the latency floor for the most common multi-intent shape.

Pair it immediately with **Priority 1.1** (AZ token matchers) so the first AZ request reaches that path at all, and **Priority 1.7** (complaint/apology canned templates) so #10, #11, #12 stop producing broken Azerbaijani.

Once these land, items in Priority 2-5 are improvements rather than blockers.

---

## 12. Final Response

1. **Local folder used:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`
2. **Report path:** `docs/claude_conversation_failure_root_cause_report.md`
3. **Code changes made:** None. Read-only analysis.
4. **Top 10 root causes:**
   1. `RoutePlan` has a single `task_type` — no native multi-intent representation.
   2. `_DSPM_PATTERNS` substring matcher misses AZ accusative `alerti` and digit-split phrases like `son 3 alert`.
   3. `is_remediation_request` branch in `heuristic_plan()` routes to single-item path even when an explicit list count is present.
   4. `SELECTED_ITEM_TASKS` dispatch discards `requested_limit`.
   5. `_resolve_plan_item` returns one item; no plural variant for "and recommendation" follow-ups.
   6. `_COMPLAINT_PATTERNS` missing AZ phrases ("bu nə deməkdi", "anlamırsan", "ne yazmisan").
   7. No deterministic AZ apology / "I misunderstood" / multi-task capability templates in `az_canned.py`.
   8. `translate_to_azerbaijani` falls back to ENGLISH text on quality failure — user sees the wrong language.
   9. Selected-item EN path still calls Ollama instead of using `render_finding_detail`.
   10. AZ output requires an EN canonical first, doubling LLM calls for AZ paths.

5. **Top 10 recommended fixes:** Priority 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7 from §10 above, plus 2.1, 2.3, 4.1.

6. **Biggest cause of slow response:** Compound AZ requests hit planner LLM + general answer LLM + translation LLM in sequence; the semaphore queue (concurrency 2) plus 60s timeout amplifies the perceived wait. Eliminating the EN-canonical→AZ-translate two-step alone removes one LLM call per AZ request.

7. **Biggest cause of misunderstanding:** The combination of `is_remediation_request` capturing "recommend" first in the elif chain *and* `SELECTED_ITEM_TASKS` being single-item-only. This is why "give me 3 alerts and recommend" silently becomes "give me 1 finding's remediation."

8. **Biggest Azerbaijani language problem:** AZ output is produced by translating an EN canonical via the local LLM, which is unreliable for short conversational UX strings (apologies, complaints, clarifications). These should be canned, not translated.

9. **Biggest missing architecture piece:** A "for each shown item" iterator skill plus a deterministic `render_list_plus_remediation` renderer. The skill registry and workflow engine added in the prior phase exist but never iterate across `last_shown_items`.

10. **Exact next implementation prompt suggestion:**

    > Implement Priority 1 from `docs/claude_conversation_failure_root_cause_report.md`:
    > (a) Extend `language._DSPM_PATTERNS` / `_TECHNICAL_TERMS` / `_AZ_WORDS` to recognise AZ inflections `alerti`, `alertin`, `alertlər`, `tapıntı*`, plus digit-split forms like "son 3 alert".
    > (b) Add a new task type `list_plus_remediation` to `planner.TaskType` and route any message that contains both a numeric count (>=1) and a remediation/recommendation cue to this task.
    > (c) Add skills `sk_per_item_remediation` and `sk_list_plus_remediation` to `skill_registry.py`.
    > (d) Add a deterministic renderer `render_list_plus_remediation(items, scan_id, lang)` to `skill_renderers.py` that emits, for each item, a list row and a remediation block, in EN and AZ.
    > (e) Wire `plan.task_type == "list_plus_remediation"` in `service.handle_chat()` to call `get_findings_by_severity(limit=N)` then for each item invoke `generate_remediation_summary` (or a per-item deterministic template) and render combined.
    > (f) Add a plural resolver `_resolve_plan_items` and route a bare "and recommendation" follow-up after a list to it.
    > (g) Add AZ complaint patterns to `_COMPLAINT_PATTERNS` and deterministic AZ apology entries to `az_canned.CANNED`.
    > (h) Add the tests listed in §9 of the report.
    > Constraints: no LLM calls in the new list+remediation path; AZ-native rendering (no EN→AZ post-translation); all 209 existing tests must still pass; no GitHub operations.

---

### Honesty Notes

- No UI testing was performed. All analysis is static.
- No real Ollama was queried. All claims about LLM behaviour are inferred from code paths.
- The hypothesis that `translate_to_azerbaijani` returned English in transcript message #4 is consistent with the code in `translator.py:196` but cannot be confirmed without log evidence; the alternative possibility is that `target_language` was resolved to `"en"` for that turn (no `language_preference_locked` yet, AZ detection score perhaps below threshold). Either possibility points to the same fix — AZ-native deterministic routing for DSPM intents.
- No code was changed by this report.
