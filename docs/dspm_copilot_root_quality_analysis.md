# DSPM Copilot — Root Quality Analysis

Deep root-cause analysis of the product-quality failures observed in the latest
real UI transcript (English-first conversation with severity/count questions,
short follow-ups, corrections, and Azerbaijani/mojibake leakage).

Branch: `copilotv2`. Source of truth was the runtime code, verified by direct
reproduction of the transcript against `handle_chat` with the provider mocked
down (`LLMError`), not the older reports.

## Reports read

- `docs/dspm_ai_copilot_overall_report_en.md`
- `docs/language_runtime_analyze_fix_report.md`
- `docs/english_first_ai_reachability_fix_report.md`
- `docs/english_first_real_ui_regression_fix_report.md`

Other files named in the prompt (`docs/language_runtime_general_report.md`,
`docs/english_first_ai_reachability_analysis_report.md`,
`docs/english_first_real_ui_regression_analysis.md`,
`docs/model_selection_analysis_report.md`,
`docs/model_selection_implementation_report.md`,
`docs/p4a_response_brainmap_contract_report.md`,
`docs/p4b_controlled_natural_verbalizer_3s_fallback_report.md`,
`docs/p4ab_structured_followup_regression_fix_report.md`) exist in `docs/` and
were used as background context; `docs/model_upgrade_benchmark_report.md` and
`docs/model_upgrade_implementation_report.md` do not exist.

## Answers to the analysis questions

### 1. Why can Azerbaijani still appear in an English conversation?

The language *decision* runtime is English-first and correct, but the final
**polish/repair layer** (`backend/copilot/conversation_polish.py`) still had
hardcoded Azerbaijani repair text that ignored the resolved response language:

- `_language_safe_fallback()` always returned
  "Cavabı Azərbaycan dilində təhlükəsiz şəkildə davam etdirirəm…" — this is the
  exact string seen after "no i mean diffrently but go ahead". Any English turn
  whose answer tripped a polish invariant (forbidden text, failed repair) was
  replaced with Azerbaijani.
- `_specific_fallback()`, `_scope_clarification()`, `UNSUPPORTED_SCAN_ANSWER`,
  and `SCAN_CLARIFICATION` were Azerbaijani-only as well.

### 2. Is Azerbaijani implemented as a special layer?

In the repair path, yes: the polish gate treated Azerbaijani as *the* safety
language. The decision layer (`language_runtime.decide_language`) treats it as
a normal language; the leak was entirely in repair/fallback text generation.

### 3. Where do manual/canned answers still bypass AI?

Deterministic canned answers are correctly fallback-first for evidence routes.
The problematic manual layer was the polish repair text (see #1) — it replaced
answers wholesale, in the wrong language, without any language gating. The
controlled verbalizer remains the primary natural path when the provider is
healthy; deterministic variants are only used on timeout/failure.

### 4. Does the model see all user requests in a safe form?

Mostly. Social/capability/meta routes flow through the brainmap + controlled
verbalizer; ambiguous non-evidence turns reach `generate_general_answer`.
Evidence routes are deterministic by design. The gap was the opposite problem:
the model saw evidence-sensitive turns it should not have answered (see #5).

### 5. Where can provider-final answer evidence-sensitive questions without tools?

`planner.heuristic_plan()`'s final `else` branch: any message that matched no
heuristic route became `task_type="general", requires_evidence=False,
requires_llm_final_answer=True`. `service._handle_chat_impl` then called
`generate_general_answer()` — a free provider-final call with **no tools, no
evidence**. "divide base on severity" and "low?" both fell into this hole
(`provider_final_called=True, tools_used=[], evidence_checked=False`).

### 6. Why did the severity breakdown get invented?

"divide base on severity" matched neither `_is_severity_distribution_question`
(intent router) nor `is_severity_distribution_request` (planner) — both
required either exact phrases ("severity distribution", "risk summary") or two
explicitly named severities. The turn fell through to the free provider path
(#5) and gemma3n invented "High-risk: 3, Medium-risk: 12, Low-risk: 25".

### 7. Why did `low?` fail despite LOW data existing?

"low?" contains a severity but no count term, no finding noun, no limit, and no
selection action, so every severity heuristic
(`severity_count_request`, `severity_list_request`) evaluated False, and the
turn fell to the same general/provider-final hole. The session context
(`last_count_scope_severities`, `last_result_type=finding_count`) was available
but no route consulted it for bare-severity messages.

### 8. Why did a correction about a wrong severity breakdown route to medium findings?

"…but that is incorrect" matched no complaint/correction detector:
`_detect_complaint_about_wrong_route` knew "wrong route", "i didnt ask", etc.,
but not "that is incorrect". The message body quotes "Medium-risk: 12", so the
severity/list keywords ("medium", "alerts", the quoted list) won routing and a
MEDIUM list was rendered.

### 9. Why did "why u give medium alerts lists?" trigger another medium list?

`_detect_why_previous_answer` required a previous-answer marker word ("said",
"answer", "cavab", …). "why u give …" has none, so the meta detector missed it
and "give" + "medium" + "alerts" + "lists" routed to the findings-list route
again — repeating exactly the behavior the user was complaining about.

### 10. Where is response language decided and can stale state override it?

`language_runtime.decide_language()` (UI selector > explicit override > clear
current-turn detection > lock > inherit > English default). Stale-state
override was fixed in the previous prompt; verified still correct. The
remaining language corruption came from the polish layer *after* the decision
(#1), not from the decision itself.

### 11. Where can broken Unicode/mojibake enter final answers?

The corrupted text is stored **inside the source code**. The Azerbaijani
fallback variants in `controlled_verbalizer._expanded_fallback_variants()` were
saved double-encoded — line 671 was literally
`"Salam! Buyur, bu gÃ¼n hansÄ± DSPM riskini aÃ§aq?"`, the exact broken greeting
from the transcript. ~84 mojibake occurrences exist across 9 modules; some are
intentional detection patterns (guardrails' `MOJIBAKE_RE`, forbidden-text
lists), but the verbalizer variants were served verbatim to users, and
`planner.py` contains ~37 corrupted match literals that silently never match
(dead heuristics — their clean duplicates carry the behavior).

### 12. Are tests checking real product invariants or only exact route behavior?

Largely route/exact-string focused. There was no test asserting: a severity
breakdown must sum to the total; a bare-severity follow-up must be
evidence-backed; a correction quoting wrong numbers must not repeat the wrong
route; a final answer must never contain mojibake; an English-route polish
repair must be English.

### 13. What architecture changes prevent similar failures in future?

1. **Language-parameterized repair layer** — every polish/repair/fallback
   renderer takes the resolved response language; Azerbaijani text can only be
   produced for `language == "az"`.
2. **Evidence guard in front of provider-final** — an evidence-sensitivity
   classifier (`_is_evidence_sensitive_question`) blocks the free
   provider-final path for any DSPM-factual turn the planner failed to route,
   returning a deterministic clarification instead of invented numbers.
3. **Concept-level routing helpers** shared by intent router and planner
   (`severity.is_severity_breakdown_request`, `severity.bare_severity_followup`)
   instead of per-phrase patches, so whole phrasing classes route to evidence.
4. **Context-aware short follow-ups** — bare severity tokens inherit the count
   task from `last_count_scope_severities` / `last_result_type`.
5. **Evidence-backed corrections** — a correction quoting severity numbers is
   re-checked against the real scan report and answered with the corrected
   breakdown.
6. **Mojibake runtime guard** — `guardrails.repair_mojibake()` runs inside
   `clean_answer_text()` on every answer, repairing cp1252/latin-1
   double-encoding regardless of where it entered.

## Additional findings

- The polish gate's scope-consistency check rewrote *legitimate* multi-severity
  answers (severity distribution, evidence-backed breakdown corrections) into
  scope clarifications because they mention severities outside the last count
  scope. Distribution/complaint/count-conflict route families are now exempt.
- `planner.py` still contains dead mojibake literals in heuristic term lists
  (harmless duplicates of clean entries). Documented as a known cleanup item;
  not repaired in this pass to keep the diff reviewable.

## Test gaps found (now covered)

`tests/test_root_quality_invariants.py` adds 18 invariant tests: English
ambiguity stays English, Azerbaijani stays clean, breakdown phrasing classes
route to evidence, counts sum to total with the provider hard-down, bare
severity follow-ups, correction recovery with real numbers, mojibake repair,
and polish-gate language correctness. Counts are computed dynamically from a
seeded per-tenant scan fixture — no hardcoded numbers.

## Architecture risks going forward

- The heuristic planner remains keyword-based; new phrasings will keep landing
  in the general branch — the evidence guard is the safety net, but routing
  quality depends on extending *concept* helpers, not phrase lists.
- The polish gate mixes many concerns (scope, language, length, script); each
  new invariant must be checked against evidence answers to avoid clobbering
  them (the scope-check bug in this pass is the canonical example).
- Source files must be saved as UTF-8; the mojibake guard hides but does not
  prevent future corrupted literals. A CI check for `MOJIBAKE_RE` over source
  literals would prevent recurrence.
