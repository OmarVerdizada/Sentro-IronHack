# Language Package Consolidation and Mixed Azerbaijani Repair Report

Date: 2026-07-03
Branch: `copilotv2`

## What Was Centralized

Added `backend/copilot/language_service.py` as the deterministic facade for active Copilot language behavior.

Facade responsibilities:

- `resolve_language`
- `normalize_user_text`
- `normalize_for_intent`
- `requested_language_from_message`
- `detect_language_complaint`
- `detect_malformed_output_complaint`
- `malformed_output_answer`
- `localized_language_complaint_answer`
- `polish_azerbaijani`
- `validate_mixed_language`
- `enforce_language`
- `localized_fallback`
- `final_language_audit`

The old language modules remain in place. `language_validator.py` now delegates its public compatibility functions to the facade.

## Active Routes Updated

- `service.py`
  - Final response enforcement now calls `language_service.enforce_language`.
  - Language complaint detection and responses use the facade.
  - Language resolution preserves selected/UI language as authoritative while keeping existing explicit-lock behavior.
- `intent_router.py`
  - Route normalization now uses `language_service.normalize_for_intent`.
- `severity.py`
  - Severity normalization now uses the same facade normalization.
- `conversation_repair.py`
  - Malformed-output complaint detection and wording now delegate to the facade.

## Mixed-Language Repair Behavior

Under Azerbaijani lock, the facade flags:

- English answer prefixes such as `Azərbaycanca cavab:` and `Azerbaijani answer:`.
- English artifact labels such as `Report artifact is ready`, `Download:`, and `Source scan:`.
- English apology/download paragraphs.
- Mixed security phrases such as `unauthorized giriş`, `restrict giriş`, and `If leaked...`.
- Hybrid remediation fragments such as `revoke or rotate the credential`.

Known repairable fragments are replaced deterministically. Full English paragraphs are replaced with a safe Azerbaijani fallback instead of calling a provider or translator.

## Azerbaijani Normalization and Polish

Added centralized normalization for active route detection:

- `saalam` -> `salam`
- `nələredəbilirsən` / `neleredebilirsen` -> capability route
- `əəd` / `eed` -> `eded`
- `tapinti`, `melumat`, `secilmis`, `istifade`, `gore`, `eded` -> native Azerbaijani prose
- `yüklüyüm` / `yukluyum` -> download/link intent normalization
- Azerbaijani severity suffixes continue to work through shared normalization.

Protected during polish:

- URLs and API paths
- filenames
- scan IDs by practical non-word boundaries
- underscore identifiers such as `file_level_finding_count` and `api_key`

## Complaint Handling

Malformed-output complaints now return the deterministic Azerbaijani explanation:

```text
Önçük Azərbaycan dilində düzgün söz deyil. Bu, əvvəlki cavabda yaranmış dil xətasıdır. Düzgün ifadə əvvəlki və ya öncəki olmalı idi. Sondakı tə isə yarımçıq qalmış cavab hissəsidir.
```

Language complaints return an Azerbaijani apology without using selected-finding context, retrieval, provider final generation, or translation.

## Provider and Translation Budget

The new facade is deterministic and offline. It does not import or call:

- Ollama/provider APIs
- translation providers
- external/cloud APIs
- shell/Git/file/browser/MCP/code-execution tools

New tests patch planner, final provider, language-understanding provider, and translator calls as hard failures for deterministic language routes.

## Files Changed

- `backend/copilot/language_service.py`
- `backend/copilot/language_validator.py`
- `backend/copilot/service.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/severity.py`
- `backend/copilot/conversation_repair.py`
- `tests/test_language_package_consolidation.py`
- `tests/test_mixed_azerbaijani_repair.py`
- `docs/language_package_consolidation_mixed_az_repair_report.md`

## Tests Added

- `tests/test_language_package_consolidation.py`
- `tests/test_mixed_azerbaijani_repair.py`

Coverage includes:

- no `Azərbaycanca cavab:` prefix on artifact/link output;
- mixed English paragraph blocked/repaired;
- mixed security phrase flagged;
- malformed word complaint;
- language complaint without retrieval or selected-finding context;
- typo/morphology normalization;
- deterministic AZ routes with no provider/translator calls;
- filenames, URLs, metrics, and identifiers preserved;
- forbidden active-route text removed.

## Commands Run

```powershell
git branch --show-current
git log --oneline -8
git status --short --untracked-files=no
python -m unittest tests.test_language_package_consolidation -v
python -m unittest tests.test_mixed_azerbaijani_repair -v
python -m compileall backend/copilot
python -m unittest tests.test_scan_delta_fix_now_workflows -v
python -m unittest tests.test_prompt6_selected_finding_teaching tests.test_prompt7_language_lock_final_validator tests.test_previous_answer_rerender -v
python -m unittest tests.test_conversation_state_v2_topic_switching -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_canonical_answer_contract tests.test_unified_count_metric_contract tests.test_canonical_answer_session_payload -v
python -m unittest tests.test_professional_copilot_followups -v
python -m unittest tests.test_current_bad_conversation_regression tests.test_aggregate_scope_remediation -v
python -m unittest tests.test_current_real_conversation_failure_fix -v
python -m unittest tests.test_language_complaint_routes tests.test_language_malformed_output_complaints tests.test_language_final_fixes -v
python -m unittest discover tests
```

## Test Result

Final targeted results:

- `python -m compileall backend/copilot`: passed.
- `tests.test_language_package_consolidation`: `Ran 5 tests ... OK`.
- `tests.test_mixed_azerbaijani_repair`: `Ran 5 tests ... OK`.
- `tests.test_scan_delta_fix_now_workflows`: `Ran 9 tests ... OK`.
- `tests.test_conversation_state_v2_topic_switching`: `Ran 9 tests ... OK`.
- `tests.test_zero_provider_performance_pass`: `Ran 5 tests ... OK`.
- Canonical/metric/session payload group: `Ran 7 tests ... OK`.
- `tests.test_professional_copilot_followups`: `Ran 12 tests ... OK`.
- Current bad conversation + aggregate remediation group: `Ran 6 tests ... OK`.
- Prompt 6/7/previous-answer group: `Ran 13 tests ... OK`.

Full discovery:

```text
python -m unittest discover tests
Ran 672 tests in 60.984s
OK
```

## Remaining Limitations

- Russian remains mostly unchanged; this prompt focused on Azerbaijani active routes.
- The facade is an incremental consolidation. Older language modules still exist and are not fully migrated.
- Some native Azerbaijani deterministic renderers intentionally keep technical English tokens such as `credential`, `secret`, `revoke`, `rotate`, `access`, and `least-privilege`.
- The mixed-language validator is deterministic and phrase/rule based; novel mixed-language leakage may need additional rules.

## Safety Notes

- No dependencies added.
- No cloud or external APIs added.
- No runtime shell/Git/file/browser/MCP/code-execution tools exposed.
- No raw secrets or sensitive values stored.
- No push performed.
- `main` was not touched.
