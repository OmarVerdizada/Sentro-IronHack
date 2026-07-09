# Current Real-Conversation Failure Analysis (Post Prompt 2–7)

**Type:** Analysis-only. No source code, tests, or Obsidian notes were modified. No commit. No push. Branch `copilotv2` was not touched beyond creating this file; `main` was never touched.

**Method:** Every root cause below was confirmed by directly invoking the existing, unmodified functions (`heuristic_plan`, `detect_compound_intents`, `_severity`, `clean_language_boilerplate`, `validate_response_language`, `render_teach_dspm`, `route_message`) with the real inputs from the transcript, read-only, in this repository's current state. Where I could not run the real Ollama model, I say so explicitly and mark the claim as inferred rather than proven.

---

## 1. Executive Summary

Prompts 2–7 fixed the *simple, single-turn, mostly-deterministic* routes (greeting, status, arithmetic, capability, one random finding, step-by-step remediation wording, and a terminal Azerbaijani validator). Those fixes hold up and are not the problem.

The failures in the new transcript are concentrated in exactly the areas Prompts 2–7 did not touch:

1. **Azerbaijani morphology defeats literal keyword/regex matching.** Suffixed forms like `kritikdi` / `kritikdir` (colloquial "is critical") do not match the literal `kritik` severity keyword almost everywhere in the codebase, so severity gets silently dropped and the system answers the wrong question.
2. **When deterministic routing fails, the system falls back to a free-form, non-evidence-grounded LLM answer** for "general" intent, which is where the contradictory `10` (vs. the correct `72`) most likely originated. Deterministic count tools (`count_findings`, `get_findings_by_severity`) are provably consistent with each other; the `10` is not explained by either of them.
3. **The pre-existing compound-workflow detector (`workflow.py`, not part of Prompts 2–7) still hijacks Prompt 6's new single-finding step-by-step path** — but only when the severity word is `kritik`/`critical`, not `high`. This is exactly why Prompt 6's own regression test (which used "high") passed while the real conversation (which used "kritik") failed.
4. **Selected-item ("current_item") context overrides meta/complaint questions.** Any message containing "niyə"/"why" is treated as "explain the risk of the selected finding," regardless of what is actually being asked, as long as a finding is still "selected" in session state.
5. **Two independent, reproducible bugs corrupt Azerbaijani prose with English fragments** (`reviewyın`, `unauthorized giriş`) — both confirmed by direct reproduction, not simulation. Prompt 7's terminal validator does not catch either, because a single Azerbaijani character anywhere in the text causes its "is this English?" check to stand down entirely.
6. **The same bug that corrupts language also wastes an LLM call** translating text that was already correct Azerbaijani, which plausibly explains part of the perceived slowness.

None of this requires an architecture rewrite. Every issue below has a narrow, localized fix.

---

## 2. What Now Works

Confirmed still-good behavior, unchanged by this analysis:

- Greeting (`Salam`) and status (`Necəsən`) are correctly split and answer in proper Azerbaijani (Prompt 2).
- Arithmetic (`5+5`, `8+9`, `1+4444+5`) is exact and instant.
- Capability answer (`nələr edəbilirsən?`) is accurate and does not overclaim.
- `get_findings_by_severity` now supports `selection_mode="random"` and returns exactly one finding when asked (Prompt 5).
- A type-aware step-by-step remediation renderer exists and is type-correct for `password` (a credential type) — it correctly recommends rotate/revoke, not masking (Prompt 6).
- A terminal Azerbaijani validator and previous-answer re-render path exist (Prompt 7) and are wired into `handle_chat`.

The problems below are about paths that go *around* this new machinery, not about the machinery itself being wrong.

---

## 3. New Failure Evidence From Transcript

| # | User message | Actual answer | Expected answer | Failure class | Likely subsystem |
|---|---|---|---|---|---|
| 1 | `192 tapıntıdan neçəsi kritikdi` | Repeats total: "Son skana görə 192 ədəd uyğun tapıntı var." | Should answer "how many of the 192 are critical" | Severity extraction miss → wrong intent | `intent_router.py::_severity()` |
| 2 | `onlardan neçəsi kritikdir?` | "192 tapıntıdan 10 ədəd kritikidir" + editorializing sentence | Correct critical count (should be 72, per later evidence) | Non-deterministic free-form answer with a number not traceable to any evidence-grounded count | `service.py::_heuristic_intent` → "general" route → provider free text |
| 3 | `bəs 10 ədəd kritik tapıntı var idi sən burda yazmısan 72` | "Son skana görə 72 ədəd CRITICAL tapıntı var." | Same (this one is actually correct/consistent) | N/A (this turn is fine) | `count_findings` deterministic path |
| 4 | `random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal` | Compound "list header (72/1) + full teaching essay" hybrid, with `reviewyın` corruption | Prompt 6's clean single-finding step-by-step output | Compound-workflow hijack of Prompt 6 path + language corruption | `workflow.py::detect_compound_intents` + `service.py::_finalize_visible_answer` |
| 5 | `bəyaqları niyə 10 dedin bəs?` | Re-explains the selected `.shadow_admin_tokens.env` finding again, with `unauthorized giriş` hybrid text | Should address the 10-vs-72 contradiction, not re-explain the finding | Selected-item context hijacks meta/complaint intent | `planner.py::heuristic_plan` (`is_risk_request`) |
| 6 | `nə əlaqə mən belə bir şey etməyini istəmədim axı` | Generic "I didn't understand you correctly" apology | Should acknowledge the specific mismatch (why finding-explanation was given instead of addressing the count conflict) | No `count_conflict`/`meta_clarification` intent exists; generic complaint fallback used | `intent_router.py` (`complaint`/`correction` routes) |

---

## 4. Count Inconsistency Analysis (192 / 10 / 72)

### 4.1 Confirmed: `_severity()` misses agglutinated Azerbaijani forms

Direct reproduction:

```text
_severity("192 tapintidan necesi kritikdi")   -> None
_severity("onlardan necesi kritikdir?")        -> None
route_message("192 tapıntıdan neçəsi kritikdi", {}).intent -> "count_findings" (severity=None)
route_message("onlardan neçəsi kritikdir?", {}).intent     -> "legacy" (no structured route matched at all)
```

`intent_router.py::_SEVERITY_ALIASES` maps the literal token `kritik` → `CRITICAL`, and `_severity()` looks for it with `\bkritik\b`. Azerbaijani is agglutinative — "kritikdi" ("is critical", colloquial) and "kritikdir" (formal) glue a copula suffix directly onto the root with no word boundary, so `\bkritik\b` never matches either form. This is not a one-off typo; it will fail for essentially **any** suffixed form of any severity word (kritikdən, kritiklərin, yüksəkdir, ...).

**Consequence chain observed in the transcript:**
- Turn "192 tapıntıdan neçəsi kritikdi" → severity=None → matches the `count_findings` contract route anyway (a plain total-count question) → repeats the total (192). This is the exact bug shown in transcript row 1.
- Turn "onlardan neçəsi kritikdir?" → severity=None, and this phrasing (no literal "tapıntı" keyword) doesn't even match `count_findings`'s trigger pattern → falls all the way to `"legacy"` intent, which is retrieval+provider (free-form LLM answer), not a deterministic count.

### 4.2 Where does `10` come from?

`_heuristic_intent()` (service.py) maps `"onlardan neçəsi kritikdir?"` to `general` (no English keyword like "critical"/"finding" is present — only the Azerbaijani "kritikdir", which none of `_heuristic_intent`'s substring checks look for). `INTENT_TOOL_MAP["general"] = ["get_executive_dashboard"]`. That tool's payload contains `summary` (which has the **true** `critical` count, i.e. 72-equivalent) and `top_risks` (only the **top 5** by risk score, mixed severities, not filtered to CRITICAL). The final answer is then LLM-generated free text over this JSON evidence — there is no deterministic, code-enforced guarantee the model reads `summary.critical` rather than miscounting/hallucinating from `top_risks` or elsewhere.

I could not execute the real Ollama model in this analysis to prove definitively that this is the exact mechanism that produced `10`. What I **can** prove is:
- `10` is not the output of any deterministic counting code in this repository for this data (see 4.3 below — both deterministic counters must agree).
- `10` numerically matches `tools.py::DEFAULT_LIMIT = 10`, `get_scan_report()`'s hardcoded `[:10]` slice, and `search_findings()`'s default `limit=10` — any of these truncation points could plausibly be the evidence the model over-read as "the total," if a different tool than `get_executive_dashboard` was actually selected by the live planner. This needs runtime instrumentation to pin down precisely (see §12 audit recommendations).
- The style of the "10" answer (an extra editorializing sentence, a typo — "Kritiki") is inconsistent with every deterministic template in this codebase, which are hand-written, terse, and typo-free. This is strong (not proof, but strong) circumstantial evidence that turn produced free text via the LLM, not a deterministic renderer.

### 4.3 `72` is the canonical, trustworthy number

`structured_queries.py::count_findings()` and `tools.py::get_findings_by_severity()` both:
- read the **same** underlying object (`read_scan_report(tenant_id)` with no `scan_id` → latest report for the tenant),
- apply the **same** predicate (`risk.level == "CRITICAL"` / `_risk_level(item) == "CRITICAL"`),
- over the **same** collection (`report["files"]`, one record per file).

These two tools cannot disagree with each other for the same report. `72` is what both would report. This makes `72` the trustworthy number and `10` the anomaly, not the reverse.

### 4.4 Is there more than one definition of "finding"?

Yes, and it matters, but not in the way it first appears:

| Concept | What it actually counts | Where |
|---|---|---|
| "finding" (count_findings, get_findings_by_severity, filter_findings) | One **file record** per matching severity (a file can have multiple `findings[]` entries inside it, but they are not separately counted) | `structured_queries.py`, `tools.py` |
| "total_findings" (get_executive_dashboard) | `sum(len(file.findings) for file in files)` — **raw per-file detection count**, a different and larger number than "matching files" | `tools.py::get_executive_dashboard` |
| "xəbərdarlıq"/alert objects | Explicitly told to the user as *not* a separate object — "findings/files kimi saxlanılır" note | `note_codes: ["findings_files_not_separate_alert_objects"]` in `get_findings_by_severity` |

So there genuinely are two different metrics in the codebase for "how many findings" — (a) matching **files** and (b) raw **detections**. The count-facing deterministic tools (`count_findings`, `filter_findings`, `get_findings_by_severity`) all consistently use (a). Only `get_executive_dashboard`'s `total_findings` field uses (b). This is a real, if narrower-than-suspected, inconsistency: it is safe as long as the "general" free-form route never gets asked a precise counting question, which is exactly what happened here.

**Canonical rule to adopt:** for any "how many findings/tapıntı" question, always use the file-level severity count from `count_findings`/`get_findings_by_severity` (metric (a)), never `get_executive_dashboard.total_findings` (metric (b)), and never let a free-form LLM answer stand in for a count.

---

## 5. Context/Meta Routing Analysis

### 5.1 Selected-item hijack, confirmed by direct reproduction

```python
heuristic_plan("bəyaqları niyə 10 dedin bəs?", metadata, {
    "current_item": {"name": ".shadow_admin_tokens.env", "severity": "CRITICAL", ...},
    "last_total_count": 192,
})
# -> intent: critical_finding_explanation
# -> task_type: critical_finding_risk_explanation
```

`planner.py::heuristic_plan()` sets `is_risk_request = _has_any(text, ("why", "risky", "riskli", "niye", "niyə"))`. This is checked with **no regard for whether a finding is actually being asked about**. Combined with `_resolve_plan_item()` picking up the still-live `current_item` from session state (set two turns earlier by the `random bir kritik tapıntı` turn), the planner reliably re-explains the selected finding for *any* message containing "niyə", including ones that are clearly about something else entirely.

### 5.2 Why do these two specific messages fail?

- `bəyaqları niyə 10 dedin bəs?` → contains "niyə" → `is_risk_request=True` → `current_item` still set → routes to `critical_finding_risk_explanation` (selected-item hijack).
- `nə əlaqə mən belə bir şey etməyini istəmədim axı` → does not contain "niyə"/"why", does not match `intent_router.py`'s `complaint_terms`/`correction_terms` lists (those look for specific English/Azerbaijani phrases like "wrong answer", "this is wrong", "eded yox", "gore yox" — this message matches none of them) → falls through to the generic `complaint`/`correction` fallback (`safe_fallback_for_route`), producing the generic "Üzr istəyirəm, sizi düzgün başa düşmədim..." text observed.

### 5.3 No intent exists for "you contradicted yourself" or "why did you say X"

There is currently no `answer_inconsistency_question`, `count_conflict_explanation`, or `why_previous_answer` intent anywhere in `intent_router.py`, `planner.py`, or `language_understanding.py`. The closest existing concept, `previous_answer_clarification` (in `language_understanding.py`), is scored for phrases like "bu ne demekdi" ("what does this mean") — a *content* clarification, not a *contradiction* complaint — and is not wired to any dedicated handler distinct from `complaint_or_misunderstanding`.

**Recommended new intents** (not implemented in this analysis):

- `count_conflict_explanation` — triggers on a numeric mismatch reference ("10", "72", "niyə fərqli", "əvvəl X dedin indi Y") combined with a previous countable answer in session state. Must not use `current_item`.
- `why_previous_answer` — triggers on "niyə ... dedin" / "why did you say" *specifically about a previous statement*, distinguished from `is_risk_request`'s "niyə" trigger by requiring a reference to something the assistant said (a number, a claim), not "this finding."
- `complaint_about_wrong_route` — generalizes `nə əlaqə` ("what does that have to do with...") style pushback, currently only caught by very narrow English phrase lists.

### 5.4 Proposed selected-item context policy

```text
Selected-item ("current_item") context should be used ONLY when the message:
  - explicitly references "this finding/bu tapıntı/bu fayl/bunu", OR
  - is itself a remediation/explanation follow-up with no other topic marker.

It must NOT be used when the message:
  - contains a language complaint,
  - contains a numeric/count contradiction reference,
  - is a general "why did you say X" question,
  - is arithmetic, small talk, or a general knowledge question,
  - is a previous-answer re-render request (Prompt 7 already handles this one correctly and runs before selected-item logic).
```

Concretely: `is_risk_request` in `planner.py::heuristic_plan()` must stop being a blanket "niyə"/"why" match — it needs to require an explicit finding/file reference (via `target_entity`, `current_item` name mention, or "bu tapıntı"/"this finding") before assuming the user means the *selected finding's* risk.

---

## 6. AI Planner Analysis

- **Is the planner strong enough?** The *structured JSON* planner (Prompt 4) is reasonably strong when it runs — but `should_use_ai_planner()` gates many of these exact failure cases into the **heuristic** planner instead (fast, deterministic, but keyword-based and therefore blind to Azerbaijani morphology and to meta/complaint nuance). The heuristic planner is what produced the selected-item hijack in §5.1.
- **Is it used for the right cases?** No — meta/correction/count-conflict questions currently have *no dedicated planner path at all*; they either fall into `is_risk_request`'s over-eager match or the generic `complaint`/`correction` contract routes. They should be classified as ambiguous-follow-up cases and either go to the structured AI planner or ask one clarifying question — never silently re-explain a stale selected item.
- **Recommendation:** extend the *retrieval-free* early-detection pattern Prompt 7 already established (`_detect_previous_answer_rerender`, `_detect_language_complaint`, both running before any tool call) with two more: `_detect_count_conflict` and `_detect_why_previous_answer`. These should run in the same "before planner, before contract route" position, so they take priority over the sticky `current_item` heuristic. This keeps the fix safe (no new execution power) and cheap (no new LLM call needed for the *detection*, only optionally for the *explanation* of the conflict itself).

---

## 7. Selected-Item Context Policy (proposed rule, restated for the fix backlog)

```text
Selected item context is used only when the user asks about "this finding", "bu tapıntı", "bu fayl", "bunu necə düzəldim".
It must not be used for complaints, count conflicts, language complaints, arithmetic, general questions, or "why did you say X?".
```

Implementation note: this is a **priority-ordering fix**, not a new subsystem. `_detect_language_complaint`/`_detect_previous_answer_rerender` (Prompt 7) already prove the pattern works — the same style of early, retrieval-free, priority-first detector needs to exist for count-conflict/why-previous-answer questions, ahead of `heuristic_plan()`'s `is_risk_request`.

---

## 8. Language Quality Analysis

Two **independent, reproduced** bugs explain every hybrid-language artifact in the transcript. Neither is caught by the Prompt 7 terminal validator.

### 8.1 Bug A — `_finalize_visible_answer` corrupts already-correct Azerbaijani text

```python
# service.py::_finalize_visible_answer
cleanup_language = "en" if target_language == "az" else ...
cleaned = clean_language_boilerplate(clean_answer_text(canonical_answer), cleanup_language)
```

This assumes `canonical_answer` is always **English text awaiting translation**. That assumption is false for renderers that already produce native Azerbaijani directly when called with `language="az"` — e.g. `render_teach_dspm`, `render_list_plus_remediation`, `render_step_by_step_remediation`. For those, `_finalize_visible_answer` still forces `cleanup_language="en"`, which applies `guardrails.py::ENGLISH_BOILERPLATE_FIXES` — including the **unbounded substring** rule `"yoxla": "review"` — to text that never needed it.

**Reproduced exactly:**

```python
render_teach_dspm(items, "az")   # correct native Azerbaijani, includes "... risk tipini yoxlayın."
clean_language_boilerplate(that_text, "en")
# -> "... risk tipini reviewyın."   <-- byte-for-byte match to the transcript
```

This also explains `"skan reviewndı"` (a variant of the same substring collision on a different "yoxla..." word) and is the single highest-confidence, most mechanically-proven bug in this analysis.

**Where it is exposed:** the compound-workflow branch (`workflow_result.combined_answer` → `_finalize_visible_answer(canonical_answer, target_language)`) has **no** language-based skip, unlike the `list_plus_remediation` branch which Prompt 6 correctly patched to skip translation when `target_language == "az"`. Since §9's compound-workflow hijack routes exactly this transcript turn through `render_teach_dspm` inside the workflow executor, it is fully exposed to this bug.

### 8.2 Bug B — Prompt 6 introduced English-only template text with no deterministic Azerbaijani phrasebook entry

`service.py::_deterministic_item_answer`'s `elif target_language == "az":` branch for the generic (non-canonical-type) selected-item path deliberately generates the answer in **English** (`_deterministic_item_answer(tool_result, "en", plan.task_type)`), relying on `_finalize_visible_answer`'s `translate_to_azerbaijani` step to translate it — even though a **fully correct native Azerbaijani** variant already exists and is one function call away: `why_it_matters(risk_types, "az")` / `short_recommendation_for_types(risk_types, "az")` (both added in Prompt 6, in `remediation_policy.py`).

The English string this produces (`"If leaked, it can enable unauthorized access, token misuse, or credential reuse."`) is **new** (introduced by Prompt 6) and is not in `translator.py::deterministic_az_translation`'s phrasebook (which only recognizes older, pre-Prompt-6 hardcoded English strings). So this text falls through to a **live LLM translation call**, which — based on the observed output (`"If leaked, it can enable unauthorized giriş, token misuse, or credential reuse."`) — either failed outright or only partially translated, after which a **word-level vocabulary substitution** (`az_vocabulary.py::apply_az_security_vocabulary`, which maps `access → giriş`) ran over still-mostly-English text, producing the hybrid.

**Fix is low-risk:** call `_deterministic_item_answer(tool_result, "az", plan.task_type)` directly instead of `"en"` + translate. The native Azerbaijani text already exists and needs no translation at all.

### 8.3 Why Prompt 7's terminal validator did not catch either bug

```python
validate_response_language("If leaked, it can enable unauthorized giriş, token misuse, or credential reuse.", "az")
# -> ok=True, violations=[]
```

`language_validator.py::_looks_like_full_english()` bails out immediately if **any** Azerbaijani-specific character is present anywhere in the text:

```python
if _AZ_CHAR_RE.search(text):
    return False
```

The word `giriş` contains `ş` — a single injected Azerbaijani word anywhere in an otherwise fully-English sentence is enough to make the "is this a full English paragraph?" check stand down entirely. Similarly, `reviewyın`/`reviewndı` sit inside sentences that are otherwise genuinely Azerbaijani, and neither exact token is in `_ASCII_AZ_VIOLATION_TOKENS` (a small curated list: `secilmis, istifade, tapinti, melumat, sualini, yazin`). The validator was built to catch *whole ASCII-Azerbaijani prose* and *whole English paragraphs* — it has no detector for **word-level hybrid corruption**, which is exactly what both Bug A and Bug B produce.

### 8.4 Recommended language policy tightening (not implemented)

- Fix the root causes (§8.1, §8.2) rather than only strengthening the validator — the validator is a safety net, not a substitute for not corrupting text in the first place.
- Add a validator check for "mixed-script word": an ASCII-only word run of 5+ letters directly adjacent (no space) to Azerbaijani-lettered content is almost always a corruption artifact (`reviewyın`, `reviewndı`) and should be flagged even when AZ characters exist elsewhere in the string.
- Add a small, explicit "must not remain in AZ prose" English-verb list (`review`, `restrict`, `revoke`, `rotate` used as bare English verbs, not as the localized `yoxlayın`, `məhdudlaşdırın`, `ləğv edin`, `rotasiya edin`) distinct from the currently-allowed noun-form technical tokens (`API key`, `JWT`, `IBAN`).
- Consistent Azerbaijani action verbs to standardize on, per the task brief: `yoxlayın`, `məhdudlaşdırın`, `ləğv edin`, `yeniləyin`/`rotasiya edin`, `silin`, `maskalayın`, `yenidən skan edin`.

---

## 9. Compound-Workflow Bypass of Prompt 6 (severity-word-dependent)

Directly reproduced:

```python
detect_compound_intents("random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal")
# -> ['sk_critical_findings_list', 'sk_teach_dspm']   (2 skills -> compound, hijacks Prompt 6)

detect_compound_intents("random high alert çıxart və nələr etməliyəm step by step başa sal")
# -> ['sk_teach_dspm']   (1 skill -> NOT compound, Prompt 6 path used correctly)
```

`workflow.py::detect_compound_intents()`'s `list_requested` condition requires `"critical" in text or "kritik" in text` before it will add `sk_critical_findings_list`. The transcript's "kritik" phrasing satisfies this; Prompt 6's own regression test used "high", which does not. `plan_workflow()` is invoked in `service.py::handle_chat` (around line 2405) **before** the `list_plus_remediation` single-finding branch (around line 2677) is ever reached, so whenever `detect_compound_intents` returns 2+ skills, Prompt 6's dedicated step-by-step renderer never runs — the older, pre-Prompt-6 workflow path (`sk_critical_findings_list` + `sk_teach_dspm`) runs instead, which:

1. still shows the true count (72, correct), avoiding a count bug here, but
2. produces a redundant "list header + full teaching essay" hybrid style rather than Prompt 6's clean single-finding template, and
3. is exposed to Bug A (§8.1) because (unlike Prompt 6's own `list_plus_remediation` branch) the compound-workflow finalization path never got the "skip translation for already-Azerbaijani text" fix.

**This was invisible to Prompt 6's test suite** because the test used a severity word ("high") that happens not to trigger the older compound detector. This is the single most important "why did tests pass but real conversation fail" finding in this report.

---

## 10. Performance Analysis

Claims here are graded by confidence based on what could be verified by reading code, since no live benchmarking was performed in this analysis-only task.

**Ruled out (verified, not a per-turn cost):**
- `check_ollama()` — only called from the `/health` endpoint, not from `handle_chat`. Not a per-message cost.
- `check_ollama_model_health()` — only called for the dedicated `ollama_status_meta` intent (user explicitly asks about model status). Not a per-message cost.
- The deterministic count/list tools (`count_findings`, `get_findings_by_severity`, `filter_findings`) are pure in-memory operations over an already-loaded JSON report — cheap.

**Likely real contributor (high confidence, root-caused in §8.1):**
- Every compound-workflow answer (and, by the same logic, any other path that calls `_finalize_visible_answer` on already-native-Azerbaijani text) triggers `translate_to_azerbaijani()`, which — because the input doesn't match any of `deterministic_az_translation`'s English-oriented patterns — falls through to a **live LLM call**, and potentially a **second** LLM call if the quality-check (`az_quality_failed`) rejects the first attempt. This is a real, avoidable, per-message LLM round-trip cost for exactly the routes (compound workflow, and any renderer called natively in "az") that should have been *zero-LLM-call* by design. `workflow_executor.py`'s own docstring states "At most 1 LLM finalization call for the entire compound workflow" — the outer `_finalize_visible_answer` call silently adds one or two more, uncounted by that guarantee.

**Plausible but unconfirmed (needs runtime instrumentation):**
- Whether the "legacy"/"general" free-form route (§4.2) is being invoked more often than intended for messages that should have matched a deterministic route (every `_severity()` regex miss silently promotes a message to a more expensive, less accurate path).
- Actual `elapsed_ms_*` distributions — the audit schema (`audit.py::log_interaction`) already has `elapsed_ms_planner`, `elapsed_ms_tools`, `elapsed_ms_provider_final`, `elapsed_ms_translation`, `elapsed_ms_rendering` fields, but nothing in this analysis captured live values to report a distribution. **Recommendation:** turn on audit log review for a real session and check whether `elapsed_ms_translation` and `provider_call_count` are non-zero for turns that should have been fully deterministic (list, count, step-by-step). That single check will directly confirm or refute the Bug-A performance claim above with real numbers.

---

## 11. Proposed Next Fix Phases

### Prompt A — Canonical count source + count-conflict resolver
- **Objective:** Make severity-word extraction suffix-tolerant; make "how many of X are Y" follow-ups resolve against the same canonical count tool as the original total; add a `count_conflict_explanation` intent that explains (not hides) a numeric contradiction using real evidence.
- **Files likely touched:** `intent_router.py` (`_severity`, `_SEVERITY_ALIASES` matching), `planner.py` (severity extraction, new intent), `service.py` (routing + a small conflict-explanation renderer), `tools.py`/`structured_queries.py` (no logic change expected, just consistent callers).
- **Tests needed:** exact transcript turns 1–3 from §3; suffixed severity forms (`kritikdi`, `kritikdir`, `kritikdən`, `yüksəkdir`); a synthetic count-conflict turn.
- **Risk:** low–medium (regex/keyword changes have wide surface; must not break Prompt 3's negation-aware limit parsing).
- **Acceptance criteria:** `_severity()` recognizes all four severities under common Azerbaijani suffixes; "192-dən neçəsi kritikdir" returns the true CRITICAL count, not the total; a deliberately contradictory prior answer produces an explanation, not a repeat or a re-explained selected finding.

### Prompt B — Meta/complaint/why-previous-answer routing
- **Objective:** Stop `is_risk_request`'s blanket "niyə"/"why" match from hijacking selected-item context; add `why_previous_answer` / `complaint_about_wrong_route` detection ahead of the sticky `current_item` heuristic, following the exact early-detection pattern Prompt 7 established for `_detect_language_complaint`/`_detect_previous_answer_rerender`.
- **Files likely touched:** `planner.py` (`is_risk_request`, `_resolve_plan_item` guard), `service.py` (new early detectors + handler, modeled on Prompt 7's), `language_understanding.py` (intent scoring for contradiction/meta questions).
- **Tests needed:** transcript turns 5–6 from §3; a control test confirming genuine "bu tapıntı niyə riskli?" style questions still route to the selected-item explanation.
- **Risk:** medium — must not regress the legitimate "why is this risky" selected-item flow that already works.
- **Acceptance criteria:** "bəyaqları niyə 10 dedin bəs?" addresses the count contradiction, not the selected finding; "bu tapıntı niyə riskli?" still explains the selected finding.

### Prompt C — Stricter Azerbaijani language validator and remediation wording cleanup
- **Objective:** Fix the two reproduced corruption bugs at the source (§8.1, §8.2) rather than only patch the validator; add a mixed-script-word detector to the validator as defense-in-depth; standardize on the Azerbaijani action-verb list from the brief.
- **Files likely touched:** `service.py` (`_finalize_visible_answer` — skip translation/cleanup when the canonical answer is already native-language; `_deterministic_item_answer` — call the native `"az"` branch instead of `"en"`+translate), `language_validator.py` (mixed-script-word check), `translator.py` (optionally extend the deterministic phrasebook for Prompt 6's new EN strings, as a belt-and-braces measure even after the direct-native-call fix).
- **Tests needed:** exact reproduction cases from §8.1/§8.2 (`render_teach_dspm` + `clean_language_boilerplate` must not corrupt `yoxlayın`); a mixed-script-word validator test (`"unauthorized giriş"` must be flagged).
- **Risk:** low — both fixes are narrow and each has a direct, already-demonstrated reproduction case to regress-test against.
- **Acceptance criteria:** the exact transcript turn 4/5 outputs no longer contain `reviewyın`/`reviewndı`/`unauthorized giriş`; Prompt 2–7 regression suites still pass.

### Prompt D — Planner trigger tuning and speed optimization
- **Objective:** Ensure compound-workflow and any other native-language render path skips `translate_to_azerbaijani` when the canonical answer did not originate in English (ties directly to Prompt C's fix, but framed here as the performance angle); confirm via audit fields that deterministic routes have `provider_call_count == 0`.
- **Files likely touched:** `service.py` (workflow finalization branch — mirror the `list_plus_remediation` skip-if-az pattern), `audit.py` (verify/extend fields already present are populated for this path).
- **Tests needed:** an audit-log assertion test that a compound-workflow AZ answer has `provider_call_count == 0`/`translator_called == False` when the underlying skills are all deterministic.
- **Risk:** low.
- **Acceptance criteria:** compound-workflow native-Azerbaijani answers make zero translation LLM calls; audit fields confirm it.

### Prompt E — Final live-transcript regression suite
- **Objective:** Freeze this exact transcript (§3's six turns, in session-continuous order) as a standing regression test so future changes cannot silently reintroduce any of these six specific failures.
- **Files likely touched:** a new `tests/test_live_transcript_regression_prompt_e.py` (or similarly named) exercising `handle_chat` turn-by-turn with a shared `conversation_id`, mocking the provider only where genuinely required.
- **Tests needed:** the six transcript turns, asserting: consistent count semantics, no selected-item hijack on the meta question, no compound-workflow bypass for "kritik" + step-by-step, no `reviewyın`/`giriş`-hybrid corruption.
- **Risk:** low (test-only).
- **Acceptance criteria:** all six turns behave as specified in §3's "Expected answer" column.

---

## 12. Exact Implementation Recommendations (no code changed here)

- **`intent_router.py`** — make `_severity()` suffix-tolerant (e.g., match `kritik` as a prefix followed by a small set of known Azerbaijani copula/case suffixes, or use a stemmed/normalized comparison instead of `\bkritik\b`).
- **`planner.py`** — narrow `is_risk_request` so bare "niyə"/"why" is not sufficient; require an explicit finding/file reference or the absence of a competing meta/count-conflict signal. Add `_detect_count_conflict`/`_detect_why_previous_answer` ahead of `heuristic_plan()`, mirroring Prompt 7's `_detect_language_complaint` placement.
- **`tools.py`** — no logic change required for the count issue itself (the deterministic tools already agree); consider renaming/documenting `get_executive_dashboard.total_findings` clearly as "raw detections, not file count" so it is never confused with the canonical count in any future free-form prompt context.
- **`structured_queries.py`** — no change needed; already consistent.
- **`session_context.py`** — add a lightweight `current_item_topic_lock` or simply stop treating `current_item` as sticky across an unrelated number of turns; consider expiring/clearing `current_item` once a message is classified as meta/complaint/count-conflict (handled at the routing layer per Prompt B, not necessarily here).
- **`language_validator.py`** — add a mixed-script/adjacent-word corruption check that does not stand down just because *some* Azerbaijani character exists elsewhere in the string.
- **`skill_renderers.py`** — no change required; `render_teach_dspm`'s native Azerbaijani output is already correct. It is the caller (`service.py`) that mishandles it.
- **`service.py`** — (a) `_finalize_visible_answer`: skip the EN-boilerplate-cleanup + translate step when the canonical answer was rendered natively in the target language (the compound-workflow branch needs the same guard Prompt 6 already added to `list_plus_remediation`); (b) `_deterministic_item_answer`'s `elif target_language == "az":` branch should call the function with `"az"` directly instead of `"en"` + downstream translation.
- **`audit.py`** — no schema change required; the fields needed for Prompt D's acceptance criteria already exist (`provider_call_count`, `translator_called`, `elapsed_ms_translation`). They just need to be checked against real data.
- **`tests/`** — add the tests enumerated in §11's per-prompt "Tests needed" and §13 below.

---

## 13. Test Recommendations

Proposed tests for the exact new transcript (none written in this analysis-only task):

```text
"192 tapıntıdan neçəsi kritikdi"
  -> assert severity extracted as CRITICAL, not None
  -> assert answer is the CRITICAL count, not the total

"onlardan neçəsi kritikdir?" (with prior total in session)
  -> assert routes to a deterministic severity-count path, not "legacy"/general
  -> assert answer matches count_findings(severity="CRITICAL")

"bəs 10 ədəd kritik tapıntı var idi sən burda yazmısan 72"
  -> assert this control turn continues to answer with the correct/consistent count (regression guard)

"bəyaqları niyə 10 dedin bəs?" (with current_item still set from 2 turns earlier)
  -> assert response does NOT re-explain the selected finding
  -> assert response addresses the 10-vs-72 discrepancy or asks a clarifying question about it

"nə əlaqə mən belə bir şey etməyini istəmədim axı"
  -> assert response is specific to the prior mismatch, not the generic complaint template
  (or, at minimum: assert it is not a re-explanation of a selected finding)

"random bir kritik tapıntı ver və step by step nələr etməliyəm başa sal"
  -> assert task_type == "list_plus_remediation" (Prompt 6 path), NOT a compound workflow
  -> assert exactly one finding is shown
  -> assert output does not contain "reviewyın", "reviewndı", or any bare English verb
  -> assert output contains proper "yoxlayın"/"məhdudlaşdırın" etc.
```

Also recommended as a defense-in-depth unit test (not tied to a specific transcript turn):

```text
clean_language_boilerplate(render_teach_dspm(items, "az"), "en")
  -> assert output == input (i.e., cleanup must be a no-op on already-native Azerbaijani text)

validate_response_language("... unauthorized giriş, token misuse ...", "az")
  -> assert ok == False (mixed-script/adjacent-word corruption must be caught)
```

---

## 14. Risks

- Overusing the AI planner for meta/count-conflict cases could slow the system further if not paired with the Prompt-D performance fix; prefer deterministic detection (regex/keyword, not LLM) for the *classification* of count-conflict/why-previous-answer, reserving any LLM call for the (rare) case where a genuinely free-form explanation is needed.
- Underusing it (pure keyword matching only, as today) is what caused the Azerbaijani-suffix misses in §4.1 — a hybrid approach (broader deterministic matching + narrow LLM fallback only on true ambiguity) is likely correct.
- Selected-item context is useful and must not be removed wholesale — only its *triggering conditions* need tightening (§5.4), or genuine "explain this finding again" follow-ups will regress.
- Canonical count definitions must be aligned with whatever the **dashboard UI** itself displays, not just internally between Copilot tools — if the UI shows "192 findings" using metric (b) (raw detections) while Copilot's `count_findings` uses metric (a) (matching files), a UI-vs-Copilot mismatch would remain even after this analysis's fixes. This needs a one-time audit of `frontend/` figures against `tools.py`/`structured_queries.py` semantics (out of scope for this analysis, but worth flagging).
- The language validator can overblock technical tokens if the mixed-script check in §8.4 is implemented too aggressively (e.g., flagging `api_key`, `risk_score`, `JWT` false-positively). Any new check must be tested against Prompt 7's existing "technical tokens allowed" test before merging.
- Session memory must continue to store only sanitized text/metadata — none of the fixes proposed here require storing anything new that touches secrets.

---

## 15. Final Recommendation

**Fix first (highest confidence, lowest risk, highest observed user impact):**
1. Prompt C's two language-corruption fixes (§8.1, §8.2) — both are reproduced, mechanically proven, narrowly scoped, and also address part of the performance concern.
2. Prompt A's severity-suffix fix in `intent_router.py::_severity()` — a small, well-isolated regex/matching change with an exceptionally high payoff (it is the direct cause of the most visible trust-breaking contradiction in the transcript).
3. Prompt B's selected-item hijack fix — slightly higher risk (must not regress legitimate "why is this risky" flows) but directly fixes the most jarring failure mode (ignoring the user's actual question).

**Do not touch yet:**
- Prompt 4's structured AI planner internals — not implicated in any of these failures.
- Prompt 5's random/next-unshown selection logic — working correctly throughout the transcript.
- Prompt 6's `remediation_policy.py` type-mapping logic — correct; the bug is entirely in *how its output is transported/rendered*, not in the mapping itself.
- Prompt 7's previous-answer re-render and language-complaint detectors — both are correctly *not* firing on these transcript turns (they were not designed to handle count-conflict/why-previous-answer, which is a genuinely new intent class, not a gap in what they already do).

**Whether one more architecture iteration is needed:** No full rewrite is warranted. What is needed is: (a) a small set of additional early, retrieval-free intent detectors following the exact pattern Prompt 7 already established, positioned ahead of the sticky-selected-item heuristic; and (b) fixing two narrow, already-reproduced rendering/finalization bugs. This is consistent with, not a departure from, the architecture direction taken in Prompts 4–7.

**Should Prompts 2–7 be considered complete but not sufficient?** Yes. Every fix made in Prompts 2–7 remains correct and should not be reverted. They were necessarily narrow (each was scoped as "a focused Prompt N implementation," per their own instructions) and did not claim to cover meta/complaint/contradiction handling, Azerbaijani morphological suffix handling, or the pre-existing compound-workflow detector — all three are real, previously-undocumented gaps this analysis has now surfaced with reproducible evidence.

---

## Final Response Summary

1. **Project folder used:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`
2. **Branch:** `copilotv2` (unchanged; never touched `main`).
3. **Files inspected:** `service.py`, `intent_router.py`, `planner.py`, `tools.py`, `structured_queries.py`, `session_context.py`, `language_validator.py`, `translator.py`, `az_vocabulary.py`, `guardrails.py`, `skill_renderers.py`, `skill_registry.py`, `workflow.py`, `workflow_executor.py`, `remediation_policy.py`, `audit.py`, `llm_client.py`, plus the low-token context/index files and Prompt 2–7 reports.
4. **Whether any files were modified:** No source code, tests, or existing Obsidian notes were modified. This report is the only new file.
5. **Report path:** `docs/current_real_conversation_failure_analysis.md`
6. **Key root causes:**
   - `intent_router.py::_severity()`'s literal `\bkritik\b` regex fails on agglutinated Azerbaijani suffix forms (`kritikdi`, `kritikdir`), silently dropping severity and misrouting count questions.
   - The `10` count most likely originated from a free-form, non-evidence-grounded LLM answer on the "general"/"legacy" fallback route, not from any deterministic counter (both deterministic counters agree and yield 72).
   - `planner.py::heuristic_plan`'s `is_risk_request` treats any "niyə"/"why" as "explain the selected finding," hijacking meta/contradiction questions whenever a `current_item` is still set.
   - `workflow.py::detect_compound_intents` still intercepts Prompt 6's dedicated single-finding step-by-step path specifically when the severity word is "kritik"/"critical" (confirmed not to trigger for "high", which is why Prompt 6's own test passed).
   - Two independently reproduced language-corruption bugs: `service.py::_finalize_visible_answer`'s blanket `cleanup_language="en"` corrupts already-native-Azerbaijani text via an unbounded substring dictionary (`"yoxla"→"review"`); and `_deterministic_item_answer`'s `"az"` branch needlessly generates English text and relies on a fragile live translation instead of calling the already-correct native Azerbaijani function.
   - Prompt 7's terminal validator does not catch either corruption because a single Azerbaijani character anywhere in the text causes its full-English-paragraph check to stand down.
7. **Top 5 next fixes:** (1) skip EN-cleanup/translation for natively-rendered Azerbaijani answers in `_finalize_visible_answer` (also fixes part of the performance concern); (2) call `_deterministic_item_answer(..., "az", ...)` directly instead of `"en"` + translate; (3) make `_severity()` suffix-tolerant for Azerbaijani severity words; (4) narrow `is_risk_request` and add early count-conflict/why-previous-answer detectors ahead of the sticky selected-item heuristic; (5) freeze this transcript as a standing regression test.
8. **Confirmation no code was changed:** Confirmed — only this new markdown report was created.
9. **Confirmation no push was performed:** Confirmed — no `git push` was run.
10. **Confirmation `main` was not touched:** Confirmed — all work stayed on `copilotv2`; `main` was never checked out or modified.
