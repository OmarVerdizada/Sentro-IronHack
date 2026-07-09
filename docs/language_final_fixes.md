# Final Language Routing Fixes

Generated: 2026-06-30

## Summary

This focused repair closes the remaining Azerbaijani/noisy-language routing gaps from the final Copilot status report. The changes keep the Copilot local-first, avoid external APIs, and preserve Ollama as the optional local provider for routes that still need model wording.

## Fixes

1. K-03 `necəsən` fast path
   - Added deterministic status handling for `necəsən`, `necesen`, `özün necəsən`, `ozun necesen`, `nə var nə yox`, `ne var ne yox`, `netersen`, and `nece gedir`.
   - These routes return Azerbaijani canned responses before planner/provider execution.
   - Audit fields show zero provider calls and `final_answer_mode=canned_variant`.

2. K-01 untracked file inclusion
   - `backend/copilot/language_understanding.py` is part of the intended Copilot language stack.
   - `tests/test_language_understanding_ai_assisted.py` and this final test file cover that layer.

3. Translator phrasebook and fallback
   - Added deterministic Azerbaijani translations for common DSPM phrases such as critical findings, remediation steps, latest scan, risk score, evidence, severity, dashboard summary, executive summary, and report generation availability.
   - If local model translation fails quality checks, the user receives a clear Azerbaijani fallback instead of broken Azerbaijani or silent English fallback.

4. Cyrillic / Russian unsupported-language handling
   - Added a deterministic unsupported-language fast response for Cyrillic input and common mojibake Russian text.
   - It does not call DSPM tools, planner, final provider, or translator.
   - It does not claim full Russian support.

5. Noisy/transliterated Azerbaijani
   - Strengthened bounded intent matching for status phrases and kept existing controlled typo correction such as `kritk -> kritik`.
   - Fillers such as `qaqa`, `qaa`, and `qa` remain removed only for routing analysis.
   - Normal English DSPM phrases such as `senior risk analyst`, `scan compliance report`, and `critical finding` are not treated as Azerbaijani small-talk.

## Tests Added

- `tests/test_language_final_fixes.py`

Coverage includes:

- `necəsən` zero-provider fast path
- ASCII `necesen` zero-provider fast path
- status variants
- ASCII and Unicode Azerbaijani capability with slang
- incomplete language complaint
- noisy critical list plus remediation
- Cyrillic/mojibake unsupported-language response
- translator bad-output blocking
- English no-overmatching

## Verification

Run:

```bash
python -m unittest tests.test_language_final_fixes -v
python -m unittest tests.test_language_understanding_ai_assisted -v
python -m compileall backend/copilot
python -m unittest discover tests
```

Optional files requested by the task, `tests/test_azerbaijani_ux_repair.py` and `tests/test_canned_response_cache.py`, do not exist in this repository.

## Remaining Limitations

- Russian is handled as unsupported-language guidance only; full Russian chat is not implemented.
- Some selected-item explanations and broad general-answer routes can still call local Ollama.
- The repository still has unrelated dirty worktree entries outside the Copilot repair scope.
