# P8 — System quality & local-security fix report

Branch: `copilotv2` (main untouched, nothing pushed).

## Summary

A focused quality + local-security pass. The system was already in strong shape
(native PDF Composer routing, scoped reports, signed artifact downloads,
per-tenant artifact isolation, constrained verbalizer, evidence gating), so this
pass fixed the one real defect surfaced by the test baseline and closed one
concrete secret-redaction gap, both test-backed. No rewrites, no new
dependencies, no cloud/network, no auth weakening.

## Reports read

See `docs/p8_system_quality_security_analysis.md` — the newest ~15 `docs/`
reports (native PDF composer, scoped reports, signed download, P5/P6/P7 runtime,
targeted debt, model upgrade, English-first, root quality, overall goal), all
re-verified against source/runtime.

## Bugs found

1. **Spelled-out plural counts misrouted.** `"...three alert and recommendation"`
   (fresh conversation) returned the single-finding remediation *clarification*
   instead of a 3-item list-plus-remediation, because the escape guard
   `_looks_like_numbered_item_reference` only recognized digit counts. The digit
   form (`"3 alert"`) already worked. This was the standing baseline failure
   `test_together_request_returns_3_items`.

## Security risks found

1. **JWTs and AWS access keys were not redacted** by `mask_sensitive_text`, so a
   bare `eyJ…` JWT or `AKIA…`/`ASIA…` key inside scanned content, a finding
   preview, or a report row could leak into chat answers, logs, and audit
   metadata.

## Files changed

```
backend/copilot/service.py          _looks_like_numbered_item_reference now also
                                     escapes on spelled-out plural counts
                                     (two..ten) + a finding/alert/item noun,
                                     mirroring the existing digit path. New
                                     module constant _PLURAL_COUNT_WORDS.
backend/copilot/masking.py          Added _JWT_RE and _AWS_KEY_RE; mask_sensitive_text
                                     now masks bare JWTs ([JWT_MASKED]) and AWS
                                     access key IDs ([KEY_MASKED]) in addition to
                                     the pre-existing patterns.
tests/test_p8_security_masking.py   NEW — 5 tests for JWT/AWS/pre-existing masking
                                     and a no-false-positive check.
docs/p8_system_quality_security_analysis.md   NEW — analysis.
docs/p8_system_quality_security_fix_report.md NEW — this report.
```

The routing fix is covered by the (previously failing, now passing) existing
test `tests/test_conversation_critical_failures.py::test_together_request_returns_3_items`,
so no duplicate test was added for it.

## PDF / report result

Verified (source + tests, not the browser): Copilot report requests use the
**native PDF Composer** path — the backend attaches a `composer_action`
(`open_pdf_composer` + resolved scope) and the frontend reuses the single
`buildExecutiveReportHtml`/`exportPdf` template; a Composer-aligned backend
HTML/PDF remains only as the downloadable saved copy. Scopes exercised by the
passing suites: full scan, MEDIUM-only, HIGH-only, CRITICAL-only, CRITICAL+HIGH,
single selected finding. Correction turns ("its same pdf", "why u sending same
pdf link", "i need only medium alerts pdf") regenerate/route to the correct
scoped report (`detect_same_pdf_complaint` + scope-change detection). No changes
were needed here; behavior confirmed via `test_copilot_native_pdf_composer`,
`test_copilot_pdf_composer_scoped_reports`, `test_current_pdf_artifact_ux`.

## Copilot runtime result

The one real routing defect is fixed; `list_plus_remediation` now triggers for
both digit and spelled-out multi-alert requests. Single-finding remediation
clarification still fires for genuine single-finding requests (verified:
`test_aggregate_scope_remediation`, `test_current_bad_conversation_regression`,
`test_current_real_conversation_failure_fix`, `test_conversation_failure_repro`,
plural-followup tests all pass). Deterministic fast paths, evidence gating, and
English-first language behavior are unchanged (full suite green).

## Artifact / download result

No changes required — confirmed hardened: 32-hex `artifact_id` validation,
storage-filename regex, `.resolve()` + `root not in path.parents` containment,
per-tenant/per-subject directories, and HMAC `dl_token` bound to
artifact/tenant/subject/expiry with unchanged JWT/API-key fallback. Suites
`test_copilot_artifact_signed_download` pass.

## Security hardening result

`mask_sensitive_text` now redacts JWTs and AWS access keys across every surface
that already used it (final answer via `answer_validator.validate_contract_answer`,
the verbalizer prompt via `controlled_verbalizer`, and audit/log paths). Verified
that `token=<jwt>` still masks via the assignment rule, bare JWTs mask via the
new rule, and non-secret text is untouched (no false positives).

## Tests added / updated

- NEW `tests/test_p8_security_masking.py` — 5 tests (bare JWT, JWT inside finding
  content, AWS key, pre-existing coverage regression, non-secret untouched).
- Existing `test_together_request_returns_3_items` now passes with the routing
  fix (no test edited).

## Commands run

```
git status / git branch --show-current / git log --oneline -10
python -m compileall backend                → clean
python -m unittest discover tests           → baseline 1071 pass / 1 fail
python -m unittest tests.test_conversation_critical_failures            → OK (33)
python -m unittest tests.test_aggregate_scope_remediation \
  tests.test_current_bad_conversation_regression \
  tests.test_current_real_conversation_failure_fix \
  tests.test_conversation_state_v2_topic_switching \
  tests.test_conversation_failure_repro                                 → OK (46)
python -m unittest tests.test_copilot_native_pdf_composer \
  tests.test_copilot_pdf_composer_scoped_reports \
  tests.test_copilot_artifact_signed_download \
  tests.test_current_pdf_artifact_ux tests.test_p7_product_ux_golden \
  tests.test_required_copilot_capabilities                              → OK (58)
python -m unittest tests.test_p8_security_masking                       → OK (5)
python -m compileall backend && python -m unittest discover tests       → OK (1077)
```

## Full test result

`python -m unittest discover tests` → **1077 passed, 0 failed** (baseline was
1071/1072; the single baseline failure is fixed and 5 new tests were added).

## Remaining risks

- Frontend/browser and live-Ollama flows were **not** exercised in a real
  browser here (no browser/Ollama environment); PDF Composer, artifact clicks,
  and provider prose were verified via source review and mocked-provider tests
  only. Stated explicitly, not claimed as UI-tested.
- Secret masking is regex-based and pattern-bounded; novel/opaque high-entropy
  tokens without a recognizable prefix or `key=`/`Bearer` context are not
  detected. A general entropy scanner was intentionally not added (out of scope,
  would risk masking legitimate identifiers).
- Reused artifact links still carry the original 5-minute `dl_token` (documented
  pre-existing behavior from the signed-download report; unchanged here).

## Confirmations

- No push performed.
- `main` was not touched — all work on `copilotv2`.
