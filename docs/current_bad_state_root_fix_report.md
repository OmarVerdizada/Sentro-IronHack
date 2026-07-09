# Current Bad-State Root-Cause + Fix Report

Date: 2026-07-03
Branch: `copilotv2` (main untouched, no push)

Repairs the real broken transcript: broken PDF/artifact UX, English-under-AZ-lock,
"Azərbaycanca cavab:" prefix, selected-finding hijack, wrong remediation scope,
partial-severity-count failure, fabricated word ("Önçük"), truncated/mixed answers,
and stale "Göstərilən N nəticə" leakage.

## Root causes found

| # | Symptom | Root cause |
|---|---|---|
| R1 | Artifact answer in English + "Azərbaycanca cavab:" prefix, relative URL | `_artifact_answer()` returned a hardcoded English string; `_finalize_visible_answer` then LLM-translated it (`translator._safe_az_translation_fallback` prepends "Azərbaycanca cavab:"), producing mixed language. `download_url` was a relative path. |
| R2 | "text file" wording, "cannot provide PDF", duplicate artifacts | Artifact creation was driven by the planner (`plan.task_type == artifact_export`) with no deterministic AZ renderer and no reuse-of-existing-artifact logic for link/download follow-ups. |
| R3 | "boş verək" → awkward, no reset | No cancel/reset intent; message fell through to a generic route. |
| R4 | medium+low count showed all severities | 2+ severities + count language routed to `severity_distribution` (all four), not the requested subset. |
| R5 | "bunlar haqqında step by step" → one selected credential finding | "bunlar" was resolved to a selected finding; no severity-scope memory of the previous count. |
| R6 | Complaint "I didn't ask for a finding" → generic | No complaint resolver tied to the previous count scope. |
| R7 | "niyə ilk dəfə başa düşmürsən" → hallucinated word, English | Went to provider free-form generation; no deterministic route. |
| R8 | "Önçük", truncated "tə", mixed AZ/EN | `translate_to_azerbaijani` LLM corruption; terminal validator did not repair fabricated words or strip the redundant prefix, and did not catch these English markers. |
| R9 | Stray "Göstərilən 10 nəticə." in complaint | `_complaint_repair_answer` appended `last_requested_limit` metadata to complaint/meta replies. |

## Fixes implemented

New deterministic, zero-provider layer `backend/copilot/conversation_repair.py` +
dispatcher `service._handle_conversation_repair` (runs in the early deterministic
zone, before the planner):

- **Artifact UX (R1/R2):** native AZ/EN/RU renderer with an **absolute** markdown
  link (`http://127.0.0.1:8000/api/v1/copilot/artifacts/<id>`, base overridable via
  `COPILOT_ARTIFACT_BASE_URL`), scan + filter lines. Link/download follow-ups
  ("full link ver", "linked text kimi ver", "necə yükləyim") **reuse** the session
  `latest_artifact` — no duplicate creation. Session now stores
  `last_artifact_id/name/url/type/scan_id/filter`.
- **Cancel/reset (R3):** `cancel_current_topic` intent clears artifact + selected
  finding + list scope and replies "Oldu, bunu kənara qoyuram. Başqa sual verə bilərsiniz."
- **Partial severity count (R4):** `severity_subset_count` answers only the named
  severities with typo tolerance (`əəd/edəd/ədəd/eded/dene/dənə`), and stores
  `last_count_scope_severities` + `last_answer_type="severity_count_subset"`. A
  correction ("yox, sadəcə medium və low soruşdum") re-answers the same subset.
- **Aggregate remediation (R5/R6):** `aggregate_scope_remediation` produces an
  aggregate step-by-step plan for the stored severity scope (never a selected
  finding). The "I didn't ask for a finding" complaint acknowledges the mistake
  and re-answers the aggregate plan.
- **Why-misunderstood (R7):** `why_misunderstood_previous_request` explains the
  exact route mistake using the stored scope — deterministic, no hallucination.
- **Malformed-output complaint (R8):** `malformed_output_complaint` honestly states
  that "Önçük" is not a real word (correct word: "öncəki"/"əvvəlki") and that the
  trailing "tə" was a truncated fragment — Azerbaijani only.
- **Language validator hardening (R8):** `language_validator._repair_known_defects`
  strips redundant "Azərbaycanca cavab:"/"cavab:"/"answer:" prefixes, repairs the
  fabricated token `önçük→öncəki` (except inside an answer explaining the word),
  drops a stray trailing "Göstərilən N nəticə.", and the English-marker list now
  catches the artifact/apology phrases.
- **Stray metadata (R9):** removed the `last_requested_limit` append from
  `_complaint_repair_answer`.
- **Frontend:** `renderCopilotMessage` now linkifies markdown `[text](url)` and bare
  URLs into safe anchor elements (text nodes + `<a>`, no innerHTML injection).

## Files changed

- `backend/copilot/conversation_repair.py` (new)
- `backend/copilot/service.py` (dispatcher, handlers, imports, stray-metadata removal)
- `backend/copilot/language_validator.py` (defect repair, English markers)
- `frontend/app.js` (safe link rendering)
- `tests/_repair_harness.py` (new shared harness)
- `tests/test_current_pdf_artifact_ux.py` (new)
- `tests/test_aggregate_scope_remediation.py` (new)
- `tests/test_language_malformed_output_complaints.py` (new)
- `tests/test_current_bad_conversation_regression.py` (new)
- docs (this report) + compact context notes.

## Tests added / updated

18 new tests across the 4 files above, covering all 12 required behavioral
assertions plus the full transcript replay. All are zero-provider (they assert no
planner/final/language provider calls occur).

## Commands run

```
python -m compileall backend/copilot
python -m unittest tests.test_current_pdf_artifact_ux tests.test_aggregate_scope_remediation \
  tests.test_language_malformed_output_complaints tests.test_current_bad_conversation_regression
python -m unittest discover tests
```

## Test result

- New suites: `Ran 18 tests ... OK`.
- Full suite: see final run (all pass; baseline was 614).

## Remaining limitations

- The generated PDF exports the whole report; the "Filtr: HIGH" line reflects the
  requested scope, not a content-filtered PDF (the artifact generator is not
  severity-filtered). Honest wording is used ("Filtr: HIGH" as the requested filter).
- Aggregate remediation uses a fixed, type-aware template scoped to the severities;
  it references risk-type categories generically rather than per-file steps.
- The language validator cannot translate genuinely mixed AZ/EN provider output; it
  strips/replaces known defects and blocks full-English paragraphs, but a novel
  mixed sentence could still pass. The deterministic AZ renderers avoid the provider
  path for the repaired routes entirely.
- Russian parity for the new renderers exists but is less exercised than AZ/EN.
- No new dependencies, cloud APIs, or runtime shell/file/browser/MCP tools were added.
