# P7 Product UX + Artifact + Verbalizer — Report

Branch: `copilotv2` (main untouched, nothing pushed).
Companion analysis: `docs/p7_product_ux_artifact_verbalizer_analysis.md`.

## Root causes found (latest real chat)

1. **Product idea/features/filter questions** had no route: they fell to the
   `general` provider-final path (generic text; "model not responding" when
   the provider was down; a raw JSON evidence dump for "how you filter the
   data" via `dspm_query`).
2. **`▁▁` artifacts** — SentencePiece word-boundary marks (U+2581) leaked by
   the local model were never stripped by `guardrails.clean_answer_text`.
3. **"go to findigs page"** — no navigation intent existed anywhere, so the
   provider hallucinated navigation claims.
4. **"how many alerts type we have"** — intent_router count route matched
   `how many` + `alert` before any type/taxonomy concept was considered.
5. **Broken PDF links** — `conversation_repair.artifact_base_url()` defaulted
   to `http://127.0.0.1:8000`, and the frontend rendered artifact links as
   plain `target=_blank` anchors: the new tab sends no Authorization header
   and the (correctly) authenticated `/artifacts/{id}` endpoint returns
   `{"detail":"Authentication required"}`.
6. **Scripted meta answers** — fact-free correction/meta templates were
   hard-blocked from the controlled verbalizer (task-name gate), and the
   brainmap classified correction turns as `AMBIGUOUS_OR_UNKNOWN`.

## Files changed

```
backend/copilot/product_help.py        NEW — deterministic product-help layer:
                                       detection (overview/features/filter-howto/
                                       navigation with typo-tolerant tab resolution/
                                       alert-types) + renderers from verified UI facts;
                                       distinct_finding_types() from real scan data
backend/copilot/meta_renderers.py      NEW — fact-free meta/correction/language
                                       template renderers extracted from service.py
backend/copilot/route_dispatcher.py    product_help candidates (navigation priority 89
                                       above artifact 88; others 72 above contract 70)
backend/copilot/service.py             _handle_product_help handler; reports-feature
                                       short-circuit in artifact-create branch; meta
                                       renderer bodies replaced by meta_renderers
                                       delegation (6037 → 5991 lines incl. additions)
backend/copilot/conversation_repair.py artifact links relative by default
                                       (COPILOT_ARTIFACT_BASE_URL now defaults empty);
                                       detect_reports_feature_request + renderer for
                                       Excel/Word/PDF-Composer routing
backend/copilot/guardrails.py          TOKEN_ARTIFACT_RE (U+2580–U+259F + U+FFFD)
                                       stripped in clean_answer_text
backend/copilot/task_types.py          product-help task specs; fact-free meta tasks
                                       (complaint_about_wrong_route,
                                       why_misunderstood_previous_request) flipped to
                                       verbalizer-eligible (FACT_FREE_META_TASKS);
                                       alert_types_breakdown fact-frozen;
                                       why_previous_answer and cancel_current_topic kept
                                       deterministic (their answers can embed evidence
                                       facts / contract-tested phrasing)
backend/copilot/response_brainmap.py   correction meta tasks classified as
                                       ASSISTANT_BEHAVIOR_META (wrong_route_correction /
                                       explain_previous_route) instead of ambiguous
backend/copilot/controlled_verbalizer.py  correction-appropriate fallback variants for
                                       the two new subtypes (en + az)
frontend/app.js                        relative /api/ markdown links linkified; Copilot
                                       artifact links (relative or legacy absolute
                                       localhost) download via authenticated fetch →
                                       blob handler with error toast
tests/test_p7_product_ux_golden.py     NEW — 19 invariant-based golden tests
tests/test_p6_runtime_consolidation.py parity oracle updated with documented P7
                                       exceptions + 2 new policy tests
tests/test_golden_real_conversations.py artifact-link assertion → auth-safe relative
tests/test_current_pdf_artifact_ux.py  same (3 assertions)
tests/test_current_bad_conversation_regression.py  same
docs/p7_product_ux_artifact_verbalizer_analysis.md  NEW
docs/p7_product_ux_artifact_verbalizer_report.md    NEW
```

## Behavior results

- **Product/help**: "what is our products main idea" → `product_overview`;
  "what our features" → `product_features` listing the real sidebar sections
  and Reports exports; "how you filter the data" → `filter_howto` describing
  the verified Findings filters (search box, severity buttons, source/type
  dropdowns) — all deterministic, zero-provider, English-first, no refusal.
- **Navigation**: "go to findigs page" (typo) → truthful instruction to open
  the Findings page from the sidebar; never claims navigation happened, never
  describes page content. "go to reports page" navigates instead of
  generating a PDF. Plain "show high findings" stays a data/list route.
- **Alert types**: "how many alerts type we have" → `alert_types_breakdown`:
  explains there is no separate alert-type object and lists the distinct
  detected types with counts from the real scan report (honest no-scan
  variant otherwise). Total-count questions still count.
- **PDF/report artifacts**: chat links are same-origin relative
  (`/api/v1/copilot/artifacts/<id>`); the frontend downloads them through an
  authenticated fetch → blob handler (legacy absolute localhost links in old
  history are intercepted too). Endpoint auth unchanged — no public
  downloads. Excel / Word-pack / PDF-Composer requests route to the existing
  Reports-tab features by their real button labels.
- **Fact-free verbalizer**: wrong-route corrections
  (`complaint_about_wrong_route`, `why_misunderstood_previous_request`) are
  verbalizer-eligible; runtime-verified both ways — provider healthy: the
  validated natural rewrite is used (invented numbers rejected by the
  validator); provider down/unknown: the deterministic draft (or a
  correction-appropriate deterministic variant) is returned. During
  verification the golden transcripts proved some correction flows attach
  evidence-backed content (real counts / severity breakdowns) under meta task
  types, so two protections were added: `why_previous_answer` was reverted to
  fact-frozen, and a runtime **content guard** blocks the verbalizer for any
  fact-free-registered meta task whose draft contains digits or severity
  words. Evidence tasks (`severity_count`, lists, `alert_types_breakdown`,
  `count_conflict_explanation`, `why_previous_answer`) stay deterministic,
  and `cancel_current_topic` keeps its contract-tested acknowledgement.
- **service.py split**: meta renderers → `meta_renderers.py`; product/nav
  logic in `product_help.py`; service delegates via thin aliases.

## Golden harness expansion

`tests/test_p7_product_ux_golden.py` — 19 tests, invariant-based (route,
language, verified-fact fragments, cleanliness, no-provider), including a
full end-to-end replay of the latest broken transcript with the provider
mocked down and a poisoned-provider proof that invented counts never win.

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_p7_product_ux_golden -v
python -m unittest tests.test_p7_product_ux_golden tests.test_p6_runtime_consolidation \
    tests.test_p5_core_runtime_fixes tests.test_root_quality_invariants \
    tests.test_english_first_real_ui_regression
python -m unittest tests.test_conversation_critical_failures tests.test_conversation_failure_repro \
    tests.test_language_final_fixes tests.test_golden_real_conversations \
    tests.test_current_pdf_artifact_ux tests.test_current_bad_conversation_regression \
    tests.test_zero_provider_performance_pass tests.test_fast_verbalizer_core \
    tests.test_greeting_status_simple_fast_paths tests.test_limit_parser_intent_router
python -m unittest discover tests
```

## Test results

- New P7 golden suite: **19/19 OK**.
- P5 + P6 + P7 + root-quality + English-first + golden + artifact bundle:
  **111 tests OK** (final run after all fixes).
- Correction/language/golden/artifact/fast-path bundle: **116 tests OK**.
- Full discovery — run honestly, three times, fixing what it surfaced:
  1. First run: 3 failures — `test_provider_failure_localized_fallback`
     ("write a short paragraph about DSPM" was hijacked by the too-loose
     product-overview detector → detector tightened for bare "dspm"
     subjects) and 2 golden-transcript failures (evidence-bearing meta
     answers replaced by fallback variants → `why_previous_answer` reverted
     to fact-frozen).
  2. Second run: 3 failures — 1 remaining evidence-substitution under
     `why_misunderstood_previous_request` (fixed with the runtime content
     guard) + the pre-existing capability-variant capitalization flake
     (passes in isolation, documented since P5).
  3. Final run: `python -m unittest discover tests` —
     **Ran 1043 tests in 312.0s — OK** (exit code 0), zero failures.

## Remaining risks

- Product-help renderers describe the UI as of this commit; if sidebar tabs
  or Reports buttons are renamed, `product_help.UI_TABS` /
  `conversation_repair._REPORTS_FEATURE_LABELS` must be updated (single
  source each).
- No structured navigation action exists in the frontend; if one is added,
  `navigation_help` should return it instead of the sidebar instruction.
- Russian ASSISTANT_BEHAVIOR_META fallback variants remain generic
  (pre-existing); correction variants were added for en/az only.
- Legacy absolute artifact URLs persisted in old session state remain
  absolute in old answers; the frontend handler intercepts them, but
  non-browser clients using them still need an Authorization header (as
  before).
- Live-Ollama behavior not re-verified end-to-end (tests mock the provider).

No push was performed; `main` was not touched.
