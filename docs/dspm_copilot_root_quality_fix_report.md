# DSPM Copilot — Root Quality Fix Report

Branch: `copilotv2` (main untouched, nothing pushed).
Companion analysis: `docs/dspm_copilot_root_quality_analysis.md`.

## What changed conceptually

1. **Repair layer is language-aware.** The final polish gate can no longer emit
   Azerbaijani into an English conversation: all repair/fallback renderers in
   `conversation_polish.py` take the resolved response language and default to
   English; Azerbaijani text is produced only for `language == "az"`.
2. **Evidence guard for provider-final.** DSPM-factual questions (counts,
   severity breakdowns, lists of alerts/findings) that the planner failed to
   route can no longer be answered by a free provider-final call. A new
   evidence-sensitivity classifier redirects them to a deterministic
   clarification with zero provider calls, so the model can never invent scan
   numbers.
3. **Concept-level severity routing.** Shared helpers in `severity.py` route
   whole phrasing classes ("divide base on severity", "break it down by
   severity", "group alerts by severity", …) to the evidence-backed severity
   distribution, in both the intent router and the planner heuristics.
4. **Context-aware short follow-ups.** Bare severity messages ("low?",
   "and high?", "what about medium") after a count/distribution answer inherit
   the count intent for that severity from session context and are answered
   from evidence.
5. **Corrections re-check evidence.** A complaint that quotes wrong severity
   numbers ("…but that is incorrect") is detected as a correction, acknowledged,
   and answered with the real severity breakdown computed from the scan report.
   "why u give medium alerts lists?"-style questions are detected as meta
   questions about a previous answer instead of triggering another list.
6. **Mojibake eliminated and guarded.** The double-encoded Azerbaijani fallback
   variants in the controlled verbalizer were repaired at the source, and a
   runtime `repair_mojibake()` guard inside `clean_answer_text()` fixes
   cp1252/latin-1 double-encoding in any final answer regardless of origin
   (clean Azerbaijani/Russian text is provably untouched — a failed round-trip
   returns the input unchanged).

## Files changed

```
backend/copilot/severity.py               is_severity_breakdown_request(), bare_severity_followup()
backend/copilot/guardrails.py             repair_mojibake() + wired into clean_answer_text()
backend/copilot/controlled_verbalizer.py  corrupted AZ fallback variant literals repaired to proper UTF-8
backend/copilot/conversation_polish.py    language-aware _language_safe_fallback/_specific_fallback/_scope_clarification,
                                          EN scan-operation answers, scope-check exemption for distribution/complaint/
                                          count-conflict/evidence-guard answers
backend/copilot/intent_router.py          breakdown concept routing; bare-severity contextual follow-up ->
                                          count_findings; "that is incorrect" family -> correction
backend/copilot/planner.py                breakdown concept routing; bare-severity follow-up -> severity_count via
                                          count context; extended wrong-route/why-previous detectors (why+you+give/show/list)
backend/copilot/service.py                extended _detect_why_previous_answer/_detect_complaint_about_wrong_route;
                                          _wrong_route_complaint_answer() with evidence-backed severity correction;
                                          _is_evidence_sensitive_question() + evidence-guard branch before
                                          generate_general_answer()
tests/test_root_quality_invariants.py     new (18 invariant tests)
docs/dspm_copilot_root_quality_analysis.md   new
docs/dspm_copilot_root_quality_fix_report.md new
```

## Tests added

`tests/test_root_quality_invariants.py` — 18 tests over product invariants,
with per-tenant seeded scan fixtures and dynamically computed expected counts
(no hardcoded numbers):

- English ambiguous turns stay English; no Azerbaijani fallback fragments.
- Azerbaijani greeting stays Azerbaijani and mojibake-free.
- "divide base on severity" → `severity_distribution`, evidence tool used,
  every per-severity count matches the report, counts sum to the total —
  verified with the provider hard-down, proving numbers cannot come from the model.
- "low?" after a MEDIUM count → `severity_count` with the real LOW count.
- Wrong-breakdown complaint → correction with real counts, wrong numbers not repeated.
- "why u give medium alerts lists?" → meta route, no repeated MEDIUM list.
- `repair_mojibake` fixes single/double encoding corruption and never alters clean text.
- Polish-gate safe fallback is English on English routes, Azerbaijani on Azerbaijani routes.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_root_quality_invariants -v
python -m unittest tests.test_english_first_ai_reachability tests.test_english_first_real_ui_regression \
    tests.test_language_runtime_dynamic_english_first tests.test_limit_parser_intent_router \
    tests.test_ai_planner_routing_preserves_fast_paths tests.test_greeting_status_simple_fast_paths \
    tests.test_conversation_critical_failures
python -m unittest discover tests
```

Plus a direct reproduction of the real transcript against `handle_chat` with
the provider mocked to fail (`LLMError`), before and after the fix.

## Full test result

- New invariants: 18/18 OK.
- Targeted regression bundle: 104 tests OK.
- Full discovery: `python -m unittest discover tests` — **Ran 968 tests in 316.124s — OK (0 failures)**.

## Before / after (reproduced transcript)

```
divide base on severity     before: provider-final invented "High: 3, Medium: 12, Low: 25"
                            after:  evidence severity_distribution — CRITICAL 72, HIGH 106, MEDIUM 13, LOW 1 (sums to 192)
low?                        before: "I am unable to provide the number of low alerts..."
                            after:  "…there are 1 LOW findings" from structured_count_findings
no i mean diffrently…       before: "Cavabı Azərbaycan dilində təhlükəsiz şəkildə davam etdirirəm…"
                            after:  English answer (English safe fallback when provider is down)
"…but that is incorrect"    before: MEDIUM findings list
                            after:  "You're right — the numbers in my earlier answer were not correct." + real breakdown
why u give medium alerts lists?  before: another MEDIUM list
                            after:  meta acknowledgement, no list
salam (fallback variant)    before: "Salam! Buyur, bu gÃ¼n hansÄ± DSPM riskini aÃ§aq?" possible
                            after:  literals repaired + runtime mojibake guard on every answer
```

## Remaining limitations

- `planner.py` still contains dead mojibake literals in heuristic term lists
  (clean duplicates carry the behavior); left for a dedicated cleanup pass.
- The evidence guard covers the `task_type == "general"` provider-final hole;
  routing for brand-new phrasings still depends on heuristics — unrouted
  evidence questions get a safe clarification, not an invented answer.
- The "why did you…" meta answer wording is serviceable but still fairly
  internal ("count route"); could be made more conversational later.
- Behavior with a live healthy Ollama was not re-verified end-to-end in this
  pass (tests mock the provider); the transcript class was verified with the
  provider down, which is the stricter case for evidence grounding.
- No push was performed; `main` was not touched.
