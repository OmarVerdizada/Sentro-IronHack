# P7 Product UX + Artifact + Verbalizer — Analysis

Branch: `copilotv2`. Companion report: `docs/p7_product_ux_artifact_verbalizer_report.md`.

## Reports read

`p6_runtime_consolidation_report/analysis`, `p5_core_runtime_fix_report/analysis`,
`targeted_runtime_code_debt_report`, `targeted_runtime_architecture_analysis`,
`dspm_copilot_root_quality_analysis/fix_report`, `model_upgrade_benchmark_report`,
`dspm_ai_copilot_overall_report_en` (as prior context from previous passes).

## Real-chat bugs reproduced (mocked provider, `handle_chat` harness)

| User message | Broken behavior (before) | Root cause |
|---|---|---|
| "what is our products main idea" | generic provider answer / "model not responding" | no product-help route: fell to `task_type=general` provider-final |
| "what our features" | generic answer with `▁▁` artifacts | same; and `clean_answer_text` never stripped SentencePiece `▁` (U+2581) marks |
| "go to findigs page" | provider hallucination describing/claiming navigation | no navigation intent anywhere; typo untouched |
| "how many alerts type we have" | "there are 6 findings" (total count) | intent_router `count_terms`("how many") + `dspm_terms`("alert") matched before any type/taxonomy concept check |
| "how you filter the data" | "cannot answer from DSPM data" / raw JSON evidence dump | routed as `dspm_query`; no product how-to route |
| PDF request | `http://127.0.0.1:8000/api/v1/copilot/artifacts/<id>` → `{"detail":"Authentication required"}` | `conversation_repair.artifact_base_url()` defaulted to absolute `http://127.0.0.1:8000`; frontend `renderMessageContent` rendered a plain `target=_blank` anchor with **no Authorization header**, and the artifacts endpoint (correctly) requires `require_role("viewer")` |

## Design chosen

1. **`product_help.py` (new)** — deterministic, zero-provider product-help
   layer answering from *verified* product facts only: the actual sidebar
   tabs and filters in `frontend/index.html`, the Reports exports (Excel /
   Word / PDF Composer), and the capability registry. Five kinds:
   `product_overview`, `product_features`, `filter_howto`, `navigation_help`
   (typo-tolerant tab resolution via `difflib` against the tab vocabulary),
   `alert_types_breakdown` (evidence-backed: distinct detected finding types
   computed from the real scan report; honest no-scan variant otherwise).
   Wired as a `route_dispatcher` candidate (navigation at priority 89 —
   above the artifact route so "go to reports page" navigates instead of
   generating a PDF; the rest at 72 — above contract routes, below
   corrections), handled in `service._handle_product_help` via
   `_meta_no_provider_response`.
2. **Artifact links auth-safe** — backend emits same-origin **relative**
   URLs (`COPILOT_ARTIFACT_BASE_URL` now defaults to empty; an env override
   still yields absolute for non-UI clients). Frontend linkifies relative
   `/api/...` markdown links and downloads Copilot artifact URLs (relative
   or legacy absolute localhost) through an authenticated
   `fetch(..., {headers: authHeaders()})` → blob handler. No insecure public
   download was added; the endpoint's auth is unchanged.
3. **Reports feature alignment** — explicit Excel / Word-pack / PDF-Composer
   requests short-circuit the artifact-create branch and route the user to
   the existing Reports-tab feature by its real button label.
4. **`▁▁` artifacts** — `guardrails.TOKEN_ARTIFACT_RE` (U+2580–U+259F block
   glyphs + replacement char) stripped in `clean_answer_text`.
5. **Fact-free meta verbalizer (planned cleanup 1.5)** — the typed task
   registry flips `complaint_about_wrong_route` and
   `why_misunderstood_previous_request` to verbalizer-eligible
   (`task_types.FACT_FREE_META_TASKS`, documented exception set), with
   correction-appropriate deterministic fallback variants and brainmap
   classification into `ASSISTANT_BEHAVIOR_META`. These drafts contain no
   DSPM facts by construction; the verbalizer's validator still rejects any
   output that introduces numbers absent from the safe draft, and the
   deterministic draft remains the B-plan. Scope was *narrowed during
   verification*: golden transcripts proved `why_previous_answer` answers can
   embed real counts/severities, so it — like `count_conflict_explanation`
   and `cancel_current_topic` (contract-tested phrase) — stays fact-frozen.
   In addition, a runtime content guard in
   `service._controlled_verbalizer_runtime_block_reason` blocks the
   verbalizer for any fact-free-registered meta task whose *actual draft*
   contains digits or severity words, so evidence attached under a meta task
   type can never be replaced by a variant or rewrite.
6. **service.py split (safe first slice)** — pure meta/correction/language
   template renderers extracted to `meta_renderers.py` (service keeps thin
   aliases); the new product/navigation logic lives in `product_help.py`
   instead of service. service.py: 6037 → 5991 lines. The large handler
   ladders were deliberately not rewritten (per the code-debt report:
   split further only after more router consolidation).

## What was deliberately NOT done

- No structured UI navigation action was invented — the frontend has no
  Copilot-driven navigation channel, so the truthful sidebar instruction is
  the correct behavior.
- Evidence gates, provider-final blocking, and deterministic DSPM renderers
  untouched except for the documented fact-free meta exceptions.
- No cloud APIs, no new dependencies, no canned-answer-as-primary: the
  product-help renderers are verified-fact deterministic drafts and are
  verbalizer-eligible for natural phrasing.
