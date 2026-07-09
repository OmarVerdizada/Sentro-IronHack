# Fast Verbalizer Product Hardening Report (Prompt 8E.5)

Date: 2026-07-05
Branch: `copilotv2`

## Scope

Analyze-and-fix pass over the Prompt 8E fast verbalizer. No new architecture
layer, no service/RouteDispatcher rewrite, no cloud APIs, no new dependencies,
`main` untouched, no push.

## Diagnosis of the 8E result

- **Runtime use was too narrow.** `run_fast_verbalizer` was only invoked from the
  `get_canned_response` branch in `service.py`, and only for `social.praise` /
  `social.thanks`. Greeting / status / greeting_status never reached it at all —
  they resolve earlier in `_handle_contract_route` (intents `greeting`,
  `small_talk_status`, `greeting_status`), so the verbalizer was inert for them.
- **Feature gate.** `COPILOT_FAST_VERBALIZER` disabled by default => every social
  turn returned the raw canned string; naturalness depended entirely on the
  provider path that ships off.
- **Fallback pools existed only for praise/thanks.** Other social families had no
  local micro-variation.
- **Metadata role budget was incomplete.** `_result_metadata` exposed
  `verbalizer/arbiter/planner/final_provider` counts but no translator count, no
  namespaced role flags, and no single-source role-budget summary. The audit and
  response allowlists (`audit._EXTRA_AUDIT_KEYS`, `service._response_metadata`)
  also had to learn any new keys or they were silently dropped.
- **Validator** was already correct for the required cases (rejects new
  numbers/urls/files/fact-terms/action-claims, accepts harmless social wording),
  but the harmless-word intent was undocumented and untested.
- **No real-Ollama smoke path** existed.

## What was fixed

### 1. Local micro-verbalization by default (zero-provider)

`verbalizer._FALLBACKS` now carries deterministic AZ + EN pools for
`social.praise`, `social.thanks`, `social.greeting`, `social.greeting_status`,
`social.status_check`, `social.casual_reaction`, `social.farewell`, and
`social.frustration_unclear`. Selection is a stable hash of `conversation_id`
(falling back to `situation_id + safe_draft`) — deterministic, no randomness,
test-stable. Pools preserve the tokens the deterministic fast-path regression
tests assert (`Salam`, `Yaxşıyam`, `Yaxşıyam, sağ ol`, `DSPM`).

### 2. Expanded runtime integration (still safe)

- `service._VERBALIZER_ELIGIBLE_SOCIAL_IDS` lists the eight social ids; the canned
  branch verbalizes any of them.
- `_handle_contract_route` now micro-verbalizes the greeting / status /
  greeting_status canned draft via `_social_decision_for_situation` +
  `_verbalize_canned_social_draft` (only when no canonical answer is involved).

`verbalizer._ELIGIBLE_SOCIAL_IDS` was widened to the same eight ids so the
provider path is reachable for them when the gate is on.

### 3. Feature gate behavior (unchanged contract)

- **Default (`COPILOT_FAST_VERBALIZER` off):** no provider / planner / translator
  call; local micro-verbalized (or draft-finalized) answer.
- **Enabled (`=1`):** only the eligible social/meta situations may call the local
  Ollama verbalizer (tiny `/no_think`, low temp, 1500 ms wrapper timeout). Invalid
  or timed-out output falls back to the local pool.

### 4. Forbidden situations still blocked

`dspm.*`, `workflow.*`, `artifact.*`, `language.*`, `safety.*`, capability factual
wording, count/list/scan-delta/fix-now, report links/status, and raw
secret/private-value requests are never routed through the verbalizer.
`tests/test_fast_verbalizer_hardening.test_factual_routes_never_verbalized_even_when_enabled`
patches `run_fast_verbalizer` to hard-fail and drives seven such messages.

### 5. Validation improvements

Added a documented `_HARMLESS_SOCIAL_ADDITIONS` set (qısa/dəqiq/birlikdə/hazır/
buyurun/short/useful/ready/quickly/…) to make the "reject facts & actions, allow
social tone" intent explicit and testable. Factual additions (numbers, urls,
files, scan/finding/report/file/link/count/tool terms) and action claims
(created/generated/downloaded/fixed/rotated/checked/scanned/…) are still rejected,
plus language prefixes and wrong-language output. Two new tests prove both sides.

### 6. Role-budget metadata

New helper `verbalizer.provider_role_budget_summary(...)` produces a single
snapshot where `provider_call_count` is the **total across all provider roles**
(so it never implies a final-answer call). `_result_metadata` now also emits
`translator_call_count`, namespaced `fast_verbalizer_provider_final_called` /
`fast_verbalizer_provider_planning_called` / `fast_verbalizer_translator_called`,
and `provider_role_budget_summary`. These keys were registered in
`audit._EXTRA_AUDIT_KEYS` and `service._response_metadata`.

Semantics for a social verbalizer turn: `provider_final_called == False`,
`provider_planning_called == False`, `translator_called == False`;
`verbalizer_call_count == 1` only when the gate is on and provider output is
accepted or attempted; the top-level `provider_final_called` /
`provider_planning_called` / `translator_called` audit fields are supplied by the
service and are never overwritten by the verbalizer (namespaced flags avoid
keyword collisions).

### 7. Optional real-Ollama smoke path

`scripts/copilot_verbalizer_smoke.py` — manual, opt-in, not part of `unittest
discover`. Sends only safe social drafts (no scan/finding/secret/artifact data),
sets `COPILOT_FAST_VERBALIZER=1`, skips cleanly (exit 0) if the provider is
unreachable, and verifies timeout behavior, no forbidden prefix, target language,
short output, and no added factual claim.

## Social/meta situations now covered

praise, thanks, greeting, greeting_status, status_check, casual_reaction,
farewell, frustration_unclear (plus clarification fallback via safe draft).

## Files changed

- `backend/copilot/verbalizer.py` — eligible-id expansion, pools,
  `provider_role_budget_summary`, richer `_result_metadata`, harmless-word set.
- `backend/copilot/service.py` — `_VERBALIZER_ELIGIBLE_SOCIAL_IDS`,
  `_social_decision_for_situation`, contract-route verbalization for greeting/
  status/greeting_status, role-budget metadata allowlist entries.
- `backend/copilot/audit.py` — new keys in `_EXTRA_AUDIT_KEYS`.
- `scripts/copilot_verbalizer_smoke.py` — new optional smoke script.
- `tests/test_fast_verbalizer_hardening.py` — new.
- `tests/test_fast_verbalizer_role_budget.py` — new.
- `docs/fast_verbalizer_product_hardening_report.md` — this report.

## Tests

New: `tests/test_fast_verbalizer_hardening.py` (11), `tests/test_fast_verbalizer_role_budget.py` (6).

Commands run (all passed):

```
python -m compileall backend/copilot
python -m unittest tests.test_fast_verbalizer_core tests.test_fast_verbalizer_validation \
    tests.test_fast_verbalizer_integration tests.test_fast_verbalizer_hardening \
    tests.test_fast_verbalizer_role_budget tests.test_zero_provider_small_talk
python -m unittest tests.test_situation_* tests.test_route_dispatcher_* \
    tests.test_greeting_status_simple_fast_paths tests.test_ai_planner_routing_preserves_fast_paths
python -m unittest tests.test_golden_real_conversations tests.test_golden_transcript_harness \
    tests.test_planner_accuracy_suite tests.test_scan_delta_fix_now_workflows \
    tests.test_conversation_state_v2_topic_switching tests.test_zero_provider_performance_pass \
    tests.test_canonical_answer_contract tests.test_professional_copilot_followups tests.test_copilot_mvp
python -m unittest discover tests
python scripts/copilot_verbalizer_smoke.py
```

Result: `python -m unittest discover tests` → `Ran 778 tests ... OK`.
Smoke script → `SMOKE PASSED` (provider path timed out and fell back safely in
this environment, which is the intended timeout/fallback demonstration).

## Limitations

- Provider verbalizer remains gated off by default; real Ollama quality was not
  quality-benchmarked, only smoke-checked for safety (timeout/prefix/language/
  length/no-fact).
- `social.casual_reaction` for a bare doubled token like `"ok"` is classified as
  `unknown.needs_ai_arbiter` by the deterministic classifier's doubled-text
  matching, so it renders via the canned `ack` family rather than the casual pool;
  the pool is still used whenever `social.casual_reaction` fires. Classifier
  matching was intentionally left unchanged (out of scope).
- Number additions are always rejected for verbalized output (safe-by-default);
  no social exception was added.

## Next recommended prompt

Prompt 8F: golden Situation Intelligence coverage — multi-turn transcripts that
assert verbalizer budgets, unknown-clarification behavior, and provider-role
metadata end to end.
