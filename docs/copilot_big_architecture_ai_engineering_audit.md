# DSPM Copilot — Big Architecture / AI-Engineering Audit

Analysis-only. No code, tests, docs-code, commits, or pushes were changed.
Branch: `copilotv2`. Date: 2026-07-03.

Scope inspected: `backend/copilot/**/*.py` (41 files), selected `tests/`, and the
context docs listed in the task. Non-Copilot backend confirmed only for data flow
(`backend/store.py` read helpers, `Principal`). Statements are cited to files /
functions; where a claim is inferred rather than directly read, it is marked
"(inferred)".

---

## 1. Executive summary

The DSPM Copilot is a **constrained, deterministic-first DSPM assistant**, not a
general agent. Its safety and correctness posture is strong: a Pydantic-validated
structured planner with a hard tool allowlist and an unsafe-tool blocklist
(`planner.py:93-130, 495-522`), a terminal Azerbaijani language validator
(`language_validator.py`), single-choke-point masking re-applied after language
enforcement (`service.py:2580-2588`), sanitized TTL-bound session memory
(`session_context.py`), and audited zero-provider fast paths.

The system is **correct and safe but architecturally sprawling**. The dominant
theme is *layer accretion*: value was added by stacking one deterministic
detector/route/renderer after another. `service.py` is 3,390 lines, `planner.py`
1,425, and there are ~13 sequential early-exit detector passes before the planner
even runs (`service.py:2632-2864`). This makes precedence fragile (two real
over-trigger regressions surfaced during the last upgrade), spreads the evidence
and language logic across many modules, and leaves three subtly different notions
of "finding count" in the codebase.

The highest-leverage next investments are **consolidation, not new features**:
(P0) a canonical Answer + Evidence contract and one count metric; (P1) a
zero-provider performance pass (AZ provider-final currently costs up to 3 Ollama
round-trips); (P2) a typed conversation-state + topic-switch model. Wow-effect
features (what-changed narrative, daily posture, fix-now top 5) become cheap and
safe *after* those foundations exist.

**Overall grade:** Safety A-, Correctness B+, Speed B, Intelligence B-,
Maintainability C+, Product polish B.

---

## 2. Current architecture map

```text
Frontend chat / CLI
  → backend/copilot/router.py  (POST /chat, /stream, /health, history, insights)
  → service.handle_chat()                      [wrapper: terminal lang validator + re-mask]
     → service._handle_chat_impl()             [orchestrator, 3390 lines]
        → language: analyze_message / understand_message / _resolve_answer_language
        → EARLY DETERMINISTIC DETECTORS (sequential, ~13):
            previous-answer rerender · language complaint · count-conflict ·
            wrong-route complaint · why-previous-answer · professional followups
        → route_message()          (intent_router.py)   [contract routes]
        → should_use_ai_planner()  (planner.py)          [gate]
        → _is_another_one_followup / _has_selection_context
        → _handle_contract_route() (deterministic renderers + structured_queries)
        → get_canned_response()    (az_canned.py)
        → plan_request()           (planner.py: heuristic + optional Ollama JSON)
        → plan_workflow()          (workflow.py) → workflow_executor.py  [compound]
        → TOOL_REGISTRY execution  (tools.py, tenant-scoped ToolResult+SourceRef)
        → renderers                (service.py _render_* / skill_renderers.py)
        → guardrails.validate_output / mask_sensitive_text / clean_answer_text
        → _finalize_visible_answer (EN→AZ translate via Ollama if needed)
     → ensure_final_response_language() + mask_sensitive_text()  [terminal]
     → save_session_context() (session_context.py) + audit.log_interaction()
  → ChatResponse
```

Two evidence engines feed answers: **`structured_queries.py`** (pure dict
functions used by contract routes) and **`tools.py`** (async, tenant-scoped,
`ToolResult`/`SourceRef`, used by planner/tool execution). `professional_workflows.py`
reads the report a third way.

---

## 3. Copilot request lifecycle (stage → owner)

| Stage | File / function | Provider? |
|---|---|---|
| HTTP entry | `router.py` chat/stream | no |
| Language resolve | `service._resolve_answer_language`, `language.analyze_message`, `language_understanding.understand_message` | `language_understanding` may call Ollama (`language_understanding.py:463`) |
| Early repairs | `service._detect_*` (rerender/complaint/count-conflict/why/wrong-route) | no |
| Professional followups | `professional_workflows.detect_professional_followup` + `service._handle_professional_followup` | no |
| Contract routing | `intent_router.route_message` | no |
| Planner gate | `planner.should_use_ai_planner` | no |
| Contract render | `service._handle_contract_route` + `structured_queries` | no |
| Canned | `az_canned.get_canned_response` | no |
| Structured planner | `planner.plan_request` → `call_ollama(json_mode)` (`planner.py:1383`) | **yes (gated)** |
| Compound workflow | `workflow.plan_workflow` → `workflow_executor` | maybe |
| Tool execution | `tools.py` via `TOOL_REGISTRY` | no (DB reads) |
| Final generation | `service.generate_*` → `_call_ollama_with_language_retry` | **yes** |
| AZ finalize | `service._finalize_visible_answer` → `translator.translate_to_azerbaijani` | **yes (2nd/3rd call)** |
| Guardrails/mask | `guardrails`, `masking`, `answer_validator` | no |
| Terminal language | `language_validator.ensure_final_response_language` | no |
| Persist | `session_context.save_session_context`, `audit.log_interaction` | no |

---

## 4. Module-by-module analysis of `backend/copilot/`

Format per module: Purpose · Key symbols · In→Out · Pipeline link · Strengths ·
Gaps · Recommendations. Grouped by role; large/critical modules get more depth.

### 4.1 Orchestration & routing

**`service.py` (3,390 lines)**
- Purpose: top-level orchestration, tool registry, contract renderers, final language enforcement, audit.
- Key: `handle_chat`, `_handle_chat_impl`, `_handle_contract_route`, `_handle_professional_followup`, `_handle_risk_type_breakdown`, `generate_selected_item_answer`, `_finalize_visible_answer`, `TOOL_REGISTRY`, ~19 `_render_*`.
- In: message, principal, conv_id, scan_id, selected_language. Out: `ChatResponse`.
- Link: the spine — every stage passes through here.
- Strengths: rigorous audit fields; zero-provider contract paths; terminal validator wrapper; re-mask after enforcement.
- Gaps: **god module**; ~13 sequential early detectors with implicit precedence; response objects assembled ad hoc per branch (no canonical Answer); AZ finalize can trigger a 2nd/3rd provider call; duplicated `read_scan_report` reads.
- Recommend: extract a typed **RouteDispatcher** (ordered rule table) and a **CanonicalAnswer** builder; split contract renderers into a module; collapse AZ translate into deterministic renderers wherever possible.

**`intent_router.py` (413)**
- Purpose: deterministic contract routing + response-language guess + AST arithmetic.
- Key: `route_message`, `normalize_for_route`, `_response_language`, `_is_severity_distribution_question`, `_detect_arithmetic`.
- Strengths: safe AST arithmetic (no eval); severity-suffix tolerant; `legacy` fallback isolates provider path.
- Gaps: `_response_language` is a *third* language decider (overlaps `language.py`, `language_understanding.py`); many string-membership heuristics; the `legacy` route is a catch-all that silently sends anything unmatched to retrieval+provider.
- Recommend: fold language decision into one resolver; make `legacy` explicit ("unclassified → planner or clarify") rather than provider-by-default.

**`planner.py` (1,425)** — see §7.

### 4.2 Evidence & tools

**`tools.py` (612)**
- Purpose: tenant-scoped async DSPM tools returning `ToolResult` + `SourceRef`.
- Key: `get_findings_by_severity` (supports `selection_mode`, `exclude_ids`), `compare_scans`, `get_posture_score`, `get_severity_distribution`, `role_filter`, `_latest_report`/`_report_by_scan_id`, `_severity_counts`, `_report_findings`.
- Strengths: complete tool surface; `role_filter` viewer redaction; selection-mode/exclusion; SourceRef grounding; scan-id-aware (`_report_by_scan_id`).
- Gaps: **`_severity_counts` counts files while `_report_findings` explodes to detections + synthesizes `permission_risk`/`public_exposure` findings** — different denominators; overlaps `structured_queries.py` (two engines).
- Recommend: designate one canonical metric module; have contract routes and tools share it.

**`structured_queries.py` (164)**
- Purpose: pure count/list/compare/summarize over report dicts (contract routes).
- Key: `count_findings`, `filter_findings`, `compare_findings`, `summarize_risks`, `normalize_finding`, `proactive_alert_summary`.
- Strengths: deterministic, testable, file-level consistent, risk-type aware.
- Gaps: parallel to `tools.py` with a *different* `normalize_finding` than `tools._format_finding_brief`; `compare_findings` is name-set diff only (no severity movement).
- Recommend: merge normalization; extend compare to severity deltas (feeds "what changed").

**`professional_workflows.py` (527)**
- Purpose: deterministic riskiest / triage / condense / risk-type breakdown / manager / technical follow-ups.
- Strengths: zero-provider; evidence lines; now names `scan_id`; conservative detection with clarification-on-missing-context; type-aware next actions.
- Gaps: reasons over `last_shown_items` (session subset) except breakdown (full scan) — a third evidence path; detection is keyword-based and lives outside `intent_router` (yet another early layer).
- Recommend: once a canonical Answer/metric exists, route these through it; consider moving detection into the unified dispatcher.

**`skills/` (`scan_comparison.py`, `scan_summary.py`, `compliance.py`), `compliance.py`, `posture.py`, `trends.py`, `insights*.py`**
- Purpose: skill-style summaries, posture score, trend analysis, insight generation/storage/hooks.
- Gaps: potential overlap between `skills/scan_comparison` and `structured_queries.compare_findings`/`tools.compare_scans`; three comparison paths (inferred). Insight subsystem (`insights.py`, `insight_store.py`, `insight_hooks.py`) appears dashboard-facing and only loosely tied to chat (inferred).
- Recommend: document which comparison/summary path is canonical; delete or clearly demote the others.

### 4.3 Rendering & remediation

**`skill_renderers.py` (976)** — 19 `render_*`; type-aware step-by-step remediation, teaching, posture, finding detail.
- Strengths: type-aware, masked, deterministic, multi-language.
- Gaps: 19 renderers here + 19 in `service.py` = **fragmented rendering**; evidence-line formats not standardized across them.
- Recommend: one renderer package with a shared evidence-block helper.

**`remediation_policy.py` (475)** — category membership + localized steps.
- Strengths: rotation only for credential types; clean category taxonomy; AZ/EN/RU.
- Gaps: taxonomy must track `classification/` detector drift; `unknown` catch-all can hide new types silently.
- Recommend: add a test that every classifier finding-type maps to a non-unknown category (drift guard).

**`az_canned.py` (724), `az_vocabulary.py` (311), `capability_registry.py`, `commands.py`, `artifacts.py`, `prompts.py`**
- Purpose: canned AZ responses, vocabulary, capability listing, slash-commands, artifact fetch, LLM prompt templates.
- Gaps: `az_canned` is large and is a *separate* early answer source (after contract route) — more layering; canned vs renderer precedence is subtle.

### 4.4 Language

**`language.py` (769), `language_detector.py` (227), `language_understanding.py` (504), `intent_router._response_language`, `language_validator.py` (225), `translator.py` (303)**
- Purpose: detection, normalization, understanding (optionally LLM), terminal validation, EN→AZ translation.
- Strengths: strong terminal AZ enforcement; ASCII-AZ polish preserves filenames/identifiers; conservative EN/RU.
- Gaps: **five modules decide/normalize language**; `language_understanding` can call Ollama (latency on a "deterministic" stage); validator can only polish ASCII-AZ or replace pure-English — **mixed AZ/EN answers pass through** (`_looks_like_full_english` returns False when any AZ char present, `language_validator.py:148-155`); RU parity partial.
- Recommend: one `language/` package with a single `resolve_language()` and `enforce_language()`; add mixed-language detection (sentence-level) with deterministic AZ fallback.

### 4.5 Memory, safety, audit

**`session_context.py` (435)** — see §8. **`memory.py` (118)** — turn history persistence.
**`guardrails.py` (497)** — injection patterns, cleanup, path/credential masking, localized fallbacks. **`masking.py` (31)** — single `mask_sensitive_text`. **`answer_validator.py` (113)** — contract-answer validation + safe fallback.
- Strengths: injection/CoT-exposure blocking; masking choke point re-applied post-enforcement; contract validation catches wrong-language/unmasked output.
- Gaps: masking correctness depends on regex coverage in `session_context`/`masking` (inferred — not exhaustively verified here); guardrails patterns are static.

**`audit.py` (356)** — structured audit with `provider_call_count`, `translator_called`, `provider_final_called`, language fields, timing buckets.
- Strengths: excellent observability primitives already present.
- Gaps: no aggregated latency/percentile view or provider-call budget alerting (data exists, no report).

**`llm_client.py` (304)** — Ollama client, health, timeouts. **`schemas.py`, `severity.py`, `router.py`, `workflow.py`, `workflow_executor.py`** — DTOs, severity parsing, HTTP surface, compound-workflow planning/execution.
- Gaps: `workflow_executor` combines multi-step answers (potential multi-provider cost); compound path least covered by the zero-provider guarantees (inferred).

---

## 5. Strengths (source-backed)

1. **Deterministic-first, audited zero-provider paths** — contract routes set `provider_call_count=0`, `translator_called=False` (`service._handle_contract_route`, `_meta_no_provider_response`).
2. **Structured planner is genuinely safe** — Pydantic schema, intent/severity/selection enums, `PLANNER_ALLOWED_TOOLS` allowlist + `UNSAFE_PLANNER_TOOLS` blocklist, confidence floor 0.35, auto-drops tools when `needs_dspm_evidence=false`, forbids provider-final for evidence questions (`planner.py:495-522`).
3. **Count consistency for contract routes** — file-level `count_findings` is the canonical count source used by count-conflict repair (`service._count_conflict_context`).
4. **Random / next-unshown** — `get_findings_by_severity(selection_mode, exclude_ids)` + session `avoided_item_ids`/`last_unshown_pool_ids`.
5. **Type-aware remediation** — rotation gated to credential types (`remediation_policy`).
6. **Previous-answer re-render** — deterministic from `last_answer_structured_payload`, no retrieval.
7. **Terminal language lock** — `ensure_final_response_language` + re-mask in `handle_chat` wrapper.
8. **Professional follow-ups** — riskiest/triage/breakdown/manager/technical, evidence-grounded, zero-provider.
9. **Safety/allowlist + local-only** — no shell/git/file/browser/MCP/code tools anywhere in the runtime path; Ollama-only.
10. **Observability** — rich audit fields already emitted per turn.

---

## 6. Deep architectural gaps

| # | Gap | Evidence | Impact |
|---|---|---|---|
| G1 | **No canonical Answer/Evidence object** — each branch builds `ChatResponse` ad hoc; 38 renderers; evidence-line format varies (breakdown only just got `scan_id`) | `service.py` + `skill_renderers.py` 19+19 | Inconsistent grounding, hard to guarantee "every fact cites evidence" |
| G2 | **Three "finding count" notions** — file-level `_severity_counts`/`count_findings` vs detection-level `_report_findings` (+ synthetic findings) | `tools.py:144-170`, `structured_queries.py:66` | Silent metric mismatch; the exact risk the project warns about |
| G3 | **Two/three evidence engines** — `tools.py`, `structured_queries.py`, `professional_workflows` each read reports differently | §4.2 | Divergent normalization/scan-selection; double maintenance |
| G4 | **~13 sequential early detectors** with implicit precedence | `service.py:2632-2864` | Order-dependent bugs (two real over-triggers last cycle); latency; hard to extend safely |
| G5 | **Untyped session dict (~30 keys)** with forward-merge stickiness; no topic-switch model | `session_context.build_context`, `service._merge_previous_list_context` | Selected-item/context hijack risk across topic changes |
| G6 | **AZ provider-final = up to 3 Ollama calls** (planner + final + translate) | `service._finalize_visible_answer:2329` | Latency on the least-deterministic path |
| G7 | **Language logic spread over 5 modules**; validator can't repair mixed AZ/EN | §4.4 | Duplication; mixed-language leakage |
| G8 | **God modules** — `service.py` 3390, `planner.py` 1425 | `wc -l` | Change risk, review difficulty |
| G9 | **Planner is gated by regex, can be overwritten, and has no eval** | `should_use_ai_planner`, `_coerce_plan` | Planner intelligence underused; corrections/context handled by heuristics not the model |
| G10 | **Compare is name-diff only; no severity movement / what-changed narrative** | `structured_queries.compare_findings` | Weak analyst storytelling |

---

## 7. AI planner analysis

**What exists (`planner.py`):** heuristic planner (`heuristic_plan`, 380 lines of rules)
+ optional structured Ollama JSON planner (`plan_request` → `validate_structured_planner_decision` → `_coerce_plan`/`_route_plan_from_decision`).
Schema `StructuredPlannerDecision` is solid: enums, clamps (limit 1–25),
confidence normalization, allowlist enforcement, `needs_dspm_evidence` ⇒ tool
drop, evidence ⇒ no provider-final.

**Strengths:** safe by construction; rejects unknown intent/severity/selection,
unsupported/unsafe tools, and low confidence (<0.35). `PLANNER_TIMEOUT` bounded.

**Weaknesses:**
- **Gating is regex, not learned** — `should_use_ai_planner` (`planner.py:525-583`) decides via keyword sets; many trusted tasks bypass the planner entirely (`_HEURISTIC_TRUSTED_TASKS`). The model is invoked *last and rarely*, so genuine ambiguity/correction understanding still rests on heuristics.
- **Output can be lost** — `_coerce_plan` and downstream mapping can overwrite planner fields to match heuristics; planner intent doesn't always reach execution intact (inferred from coerce logic).
- **No evaluation harness** — planner decisions are only tested with mocked JSON in unit tests; no golden-transcript accuracy metric, no confidence-calibration check.
- **Context/correction is shallow** — planner prompt gets a compact `session_summary`, but multi-turn correction ("no, I meant critical") relies on `should_use_ai_planner` catching negation keywords, not on structured state.

**Recommendation:** keep deterministic dominance for obvious routes, but (a) make
planner the single fallback for everything currently going to `legacy`; (b) stop
overwriting validated planner fields; (c) add a planner eval harness with a golden
set; (d) feed typed conversation-state (see §8) into the planner prompt.

---

## 8. Session memory analysis

**Stored (`session_context.build_context`):** language state, `last_intent`,
`last_result_type`, `last_shown_items` (≤20, sanitized), `last_item`/`current_item`,
`avoided_item_ids` (≤50), `last_unshown_pool_ids` (≤100), `last_requested_severity/limit`,
`last_selection_mode`, `last_task_type`, `last_answer_text/summary/language`,
`last_answer_structured_payload`, extracted entities/actions. TTL-bound
(`SESSION_TTL_SECONDS`), sanitized via path/credential regex (`sanitize_text`).

**Strengths:** genuinely safe (no raw paths/secrets), capped, TTL-swept, supports
another-one/this-finding/re-render.

**Gaps:**
- **Untyped dict** (~30 keys) → drift and defensive `.get` everywhere.
- **Forward-merge stickiness** (`_merge_previous_list_context`) copies selected-item context forward even when the new turn is a topic change → hijack risk (partly mitigated by "explicit reference required" discipline, but not modeled).
- **No topic/entity switch detection** — nothing marks "user moved from findings to posture", so stale `last_shown_items` can be reused.
- **No manager/technical mode memory** — the new manager/technical follow-ups don't persist a preferred framing.
- **No condense/summary state** — condense reads `last_answer_text` but doesn't remember the user prefers short answers.

**Recommendation:** introduce a typed `ConversationState` dataclass with an
explicit `topic` and `focus_entity`, a `switch_detected` signal, and a
`preferred_framing`/`verbosity` field; migrate the dict behind it with backward
compatibility.

---

## 9. Language / Azerbaijani analysis

**Strengths:** UI-selected language authoritative; terminal AZ lock; ASCII-AZ
polish that preserves filenames/identifiers; native AZ deterministic renderers;
EN/RU fallbacks.

**Gaps:** (1) five modules touch language; (2) `language_understanding` may call
Ollama during a nominally deterministic stage; (3) **mixed AZ/EN not repairable** —
`_looks_like_full_english` bails if any AZ char is present, so a provider answer
that is 70% English but sprinkled with AZ passes; (4) EN→AZ translation is an
extra Ollama call; (5) morphology/suffix handling is ad hoc (regex sets in
`intent_router`, `severity`, `planner`); (6) RU parity partial.

**Practical local-only plan:** consolidate to one `resolve_language()` +
`enforce_language()`; add sentence-level mixed-language detection with a
deterministic AZ fallback; expand the deterministic renderer coverage so AZ almost
never needs the EN→AZ translate call; add an AZ morphology test set (suffix
variants of severity/count/finding terms).

---

## 10. Remediation / workflow analysis

**Remediation:** `remediation_policy` is the strongest subsystem — deterministic,
type-aware, rotation-gated, trilingual, masked. Risk: taxonomy drift vs
`classification/` detectors; `unknown` silently absorbs new types.

**Workflow:** `workflow.py`/`workflow_executor.py` handle compound requests
(list+remediation) by combining step answers. This is the **least
zero-provider-guaranteed** path and the most likely multi-provider-cost path
(inferred). Compound requests are also where planner and deterministic routes most
overlap.

**Recommendation:** drift-guard test for remediation taxonomy; audit the compound
path's provider-call count and prefer deterministic composition (the professional
`triage`/`list_plus_remediation` renderers already show this is feasible).

---

## 11. Performance analysis

**Confirmed zero-provider:** contract routes, professional followups, count/list/
severity-distribution/posture/compare contract paths, canned, early repairs.

**Latency sources (ranked):**
1. **AZ provider-final answers = up to 3 Ollama calls** (planner JSON + final gen + `translate_to_azerbaijani`, `service.py:2329`). Biggest avoidable cost.
2. `language_understanding.understand_message` optional Ollama (`language_understanding.py:463`) on many turns.
3. Compound workflow multi-step generation (`workflow_executor`).
4. `_call_ollama_with_language_retry` can issue a **second** generation on language-retry (`service.py:2410-2426`).
5. Repeated `read_scan_report` reads within a single turn (I removed one such double-read in the breakdown path; others may remain).
6. Session JSON serialize/read per turn (`session_context` reads+rewrites file on load).

**Recommendations:** (a) expand deterministic AZ renderers to avoid EN→AZ
translate; (b) make `understand_message` provider-optional/cached per turn;
(c) cache the loaded report on the request object; (d) add an audit-driven
provider-call budget assertion in tests for each route class.

---

## 12. Safety / privacy analysis

**Strong:** no runtime shell/git/file/browser/MCP/code tools anywhere;
`UNSAFE_PLANNER_TOOLS` blocklist + allowlist; injection/CoT-exposure patterns
(`guardrails`); masking choke point re-applied after language enforcement;
tenant-scoped tools + `role_filter`; sanitized/TTL session memory; encrypted vault
upstream.

**Watch items:**
- Masking robustness depends entirely on regex coverage in `masking.py` (31 lines) + `session_context` patterns — a novel secret shape could slip; no positive test that renderer outputs are always masked for every finding type (inferred).
- `legacy` route sends unclassified input to provider generation; prompt-injection surface is there, mitigated by guardrails but not eliminated.
- Debug search-findings route gated by `COPILOT_ENABLE_DEBUG_TOOLS` — ensure it stays off by default (confirm in deploy).
- `language_understanding` provider call means a "deterministic" turn can still reach the model — audit that this can't leak evidence.

**Recommendations:** add a fuzz/property test asserting no unmasked secret pattern
survives any renderer; document the debug-tool default; treat the `legacy` path as
"planner-or-clarify" to shrink the free-form provider surface.

---

## 13. Testing / evaluation analysis

**Now:** 55 test files; strong on routing precedence, language lock, remediation
type-mapping, random/next-unshown, session selection, provider-call assertions on
fast paths, contract regressions.

**Blind spots (as an AI-product eval):**
- No **golden multi-turn transcript** suite (only single-turn + a few 2-turn).
- No **planner accuracy/calibration** eval (only mocked-JSON unit tests).
- No **latency / provider-call budget** assertions per route class.
- No **AZ morphology** suite (suffix variants) or **mixed-language leakage** test.
- No **scan-delta / what-changed** behavioral tests (compare is thin).
- No **manager vs technical framing** style assertions beyond presence.
- No **hallucination/no-evidence** adversarial suite ("invent a finding" refusals).
- No **masking property test** across all finding types.

**Recommendation:** stand up a golden-transcript harness (input → expected
route/intent/provider-count/evidence-present/language) and a small planner eval
set; add budget and morphology suites.

---

## 14. Product / wow-effect opportunity analysis

| Feature | Value | Data needed | Files likely | Risk | Det/AI |
|---|---|---|---|---|---|
| What-changed narrative (scan delta) | High | scan_history ≥2 | `structured_queries.compare_findings` (+severity delta), new renderer | Low | Deterministic |
| Fix-now Top 5 (whole scan) | High | latest report | `tools`/`structured_queries`, renderer | Low | Deterministic |
| Daily posture summary | Med-High | posture + history | `posture.py`, `trends.py`, renderer | Low | Deterministic |
| Risk-type heatmap explanation | Med | report risk_types | `structured_queries.summarize_risks`, renderer | Low | Deterministic |
| Blast-radius explanation | High | permissions/ACL in report | `tools`, renderer | Med (data completeness) | Deterministic + AI phrasing |
| Owner/team suggestion | Med | file owner metadata (if present) | `tools`, renderer | Med (metadata may be absent) | Deterministic |
| Manager⇄technical toggle memory | Med | session mode | `session_context`, `professional_workflows` | Low | Deterministic |
| Suggested-next chips | Med | last intent/context | `service`/renderer | Low | Deterministic |
| Confidence + source labels on answers | Med-High | existing SourceRef/audit | canonical Answer object | Low | Deterministic |
| Risk-trend narrative | Med | trend_analysis | `trends.py`, renderer | Low | Deterministic + AI phrasing |
| Export-ready remediation plan | High | backend export support | needs backend export endpoint | Med (don't claim export unless backend does it) | Deterministic |

Nearly every high-value feature is **deterministic** and unlocked by the
canonical Answer + severity-delta compare foundations.

---

## 15. What should be deterministic vs AI-planned (policy table)

| Class | Examples | Decision |
|---|---|---|
| Deterministic (zero-provider) | greeting, status, arithmetic, capability, counts, severity distribution, risk-type breakdown, selected-finding detail, step-by-step remediation from a known finding, language complaint, count conflict, previous-answer re-render, riskiest/triage/manager/technical from known list, what-changed, fix-now top 5 | **Deterministic renderer** |
| AI-planned (structured JSON only) | ambiguous multi-intent, unclear references, compound workflows, manager-vs-technical framing when unclear, "what changed?" phrased vaguely, clarifying-question generation, free-form explanation when no deterministic renderer fits | **Planner → validated decision → tool → renderer** |
| Provider final prose | only when no deterministic renderer can safely answer; **never** for raw count/list/finding facts; **never** without evidence | **Rare, evidence-gated** |

Current system mostly matches this, but (a) too much goes to `legacy`/provider by
default, and (b) planner is invoked too late to shape genuinely ambiguous turns.

---

## 16. Prioritized fix roadmap

### P0 — Critical correctness / trust
- **Objective:** one canonical Answer + Evidence contract and one finding-count metric.
- **Why:** removes G1/G2/G3; guarantees every fact cites `scan_id`/severity/count-source; kills metric ambiguity.
- **Files:** new `answer.py` (CanonicalAnswer), unify `structured_queries`/`tools` metrics, `service` renderers, `professional_workflows`.
- **Tests:** evidence-present + metric-consistency across count/list/breakdown/compare.
- **Risk:** Med (touches many renderers). **Acceptance:** every DSPM answer carries a structured evidence block; count(X) identical across all routes.

### P1 — Speed / zero-provider optimization
- **Objective:** eliminate avoidable Ollama calls, esp. AZ finalize (3→1) and provider language-understanding.
- **Why:** G6; latency on AZ path.
- **Files:** `service._finalize_visible_answer`, deterministic AZ renderers, `language_understanding`, report caching.
- **Tests:** provider-call-budget assertions per route class.
- **Risk:** Low-Med. **Acceptance:** AZ deterministic answers make 0 provider calls; provider-final AZ ≤1 extra call.

### P2 — Conversation intelligence / typed memory
- **Objective:** `ConversationState` with topic/focus/switch detection + framing/verbosity memory.
- **Why:** G5; hijack risk, better follow-ups.
- **Files:** `session_context`, `service` merge logic, `planner` prompt.
- **Tests:** topic-switch drops stale selection; framing persists.
- **Risk:** Med (compat). **Acceptance:** topic change discards stale `last_shown_items`; no selected-item hijack.

### P3 — Professional DSPM workflows
- **Objective:** what-changed narrative, fix-now Top 5, daily posture, risk-type heatmap.
- **Why:** analyst-grade storytelling; product wow.
- **Files:** `structured_queries` (severity delta), `posture`/`trends`, renderers.
- **Tests:** delta correctness with/without previous scan.
- **Risk:** Low. **Acceptance:** deterministic, evidence-cited, zero-provider.

### P4 — Language / Azerbaijani polish
- **Objective:** one language resolver/enforcer; mixed-language repair; AZ morphology set.
- **Why:** G7; mixed-language leakage.
- **Files:** new `language/` package, `language_validator`.
- **Tests:** mixed AZ/EN → AZ fallback; suffix morphology.
- **Risk:** Med. **Acceptance:** no mixed-language answer under AZ lock.

### P5 — Evaluation / observability
- **Objective:** golden-transcript harness + planner eval + latency dashboard from audit.
- **Why:** §13 blind spots.
- **Files:** new `tests/golden/`, audit aggregation script.
- **Tests:** the harness itself.
- **Risk:** Low. **Acceptance:** CI reports route accuracy, provider budget, language pass-rate.

### P6 — Product wow-effect
- **Objective:** suggested-next chips, confidence/source labels, export-ready plan (only if backend supports export), blast-radius.
- **Why:** §14.
- **Files:** canonical Answer, renderers, frontend contract.
- **Risk:** Low-Med. **Acceptance:** features are deterministic, evidence-backed, never claim un-done actions.

---

## 17. Suggested prompt split for future implementation

```text
Prompt 1 — Canonical Answer Object and Unified Evidence/Count Contract   (P0)
Prompt 2 — Zero-Provider Performance Pass (AZ finalize 3→1, budgets)     (P1)
Prompt 3 — Typed ConversationState v2 + Topic/Focus Switching            (P2)
Prompt 4 — Scan Delta / "What Changed" + Fix-Now Top 5 Workflows         (P3)
Prompt 5 — Language Package Consolidation + Mixed-AZ Repair + Morphology (P4)
Prompt 6 — Golden Transcript Eval Harness + Planner Accuracy Suite       (P5)
Prompt 7 — Early-Layer Consolidation into a Typed RouteDispatcher        (G4/G8)
Prompt 8 — Product Polish: Suggested-Next Chips + Confidence/Source Labels (P6)
```

---

## 18. Risk assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Metric ambiguity produces wrong counts | Med | High | P0 canonical metric |
| Early-layer precedence regressions | Med | Med | P7 dispatcher + precedence tests |
| Selected-item hijack on topic switch | Med | Med | P2 typed state |
| AZ latency / mixed-language leakage | Med | Med | P1/P4 |
| Planner underused / drifts | Low-Med | Med | P6 eval harness |
| Refactor breaks 614 passing tests | Med | High | Incremental, test-first, keep contracts |
| Taxonomy drift (new detector types) | Low | Med | drift-guard test |

---

## 19. Final recommendation

The Copilot is **safe and correct enough to ship as an analyst assistant today**,
but it has hit the ceiling of the "stack another deterministic layer" strategy.
The next phase should be **consolidation before expansion**: a canonical
Answer/Evidence/metric contract (P0), a zero-provider speed pass (P1), and typed
conversation state (P2). These three remove the deepest gaps (G1–G6) and make the
wow-effect features (P3/P6) small, deterministic, and safe. Do **not** add a
vector DB, cloud APIs, or agent tools — the local-only, allowlisted design is a
feature, not a limitation.

---

## 20. Honesty notes / confidence

- Directly read this session: `planner.py` (schema/gate/allowlist), `tools.py`
  (metrics/selection), `intent_router.py`, `structured_queries.py`,
  `session_context.py`, `professional_workflows.py`, `language_validator.py`,
  `service.py` (lifecycle, finalize, handlers), plus greps across all modules.
- Marked "(inferred)": `workflow_executor` provider cost, `skills/` overlap,
  insight subsystem coupling, exhaustive masking coverage. These need a follow-up
  read before acting.
- No behavior was changed; test suite (614) not re-run this session (analysis-only).
```
