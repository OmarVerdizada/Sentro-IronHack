# English-First Real UI Regression Fix Report

## Files Changed

- `backend/copilot/language_runtime.py`
- `backend/copilot/language_detector.py`
- `backend/copilot/schemas.py`
- `backend/copilot/router.py`
- `backend/copilot/service.py`
- `backend/copilot/planner.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/az_canned.py`
- `tests/test_english_first_real_ui_regression.py`
- related language/golden/runtime regression tests

## Fixes Implemented

- Added `selected_language_source` and made legacy/absent selected-language payloads non-authoritative.
- Reordered backend language resolution so explicit current-message instructions and clear current language beat stale UI/session language.
- Added detection for `english!`, `ingilis dilində cavab verməliydin`, and `yox azərbaycan dilində danışma`.
- Prevented language mentions such as “Why are you speaking Azerbaijani?” from locking Azerbaijani.
- Kept capability answers concise and positive by default; limitations appear only when asked.
- Removed Azerbaijani as the global unsupported-script fallback for non-Azerbaijani responses.
- Exposed safe language/brainmap/verbalizer metadata on early deterministic paths.
- Added English-route Azerbaijani leakage regression coverage.

## Before/After Transcript

Before, stale `selected_language="az"` caused:

- `hello` -> Azerbaijani greeting
- `speak english` -> “Azərbaycan dilində cavab verəcəyəm.”
- `yox azərbaycan dilində danışma` -> Azerbaijani complaint/fallback

After direct and HTTP reproduction with stale `selected_language="az"`:

- `hello`, `Hello?`, `how are u?`, `What can u do?` -> English
- `speak english`, `english!` -> `I will answer in English.`
- `ingilis dilində cavab verməliydin` -> English
- `yox azərbaycan dilində danışma` -> English

## Tests Added/Updated

- Added `tests/test_english_first_real_ui_regression.py`.
- Updated selector, multilingual, capability, provider-fallback, golden, and language complaint tests to reflect English-first current-turn priority.

## Commands Run

- `git status`
- `git branch --show-current`
- `git log --oneline -8`
- `ollama list` (failed: command not recognized in PowerShell)
- `python -m compileall backend/copilot`
- `python -m unittest tests.test_english_first_real_ui_regression -v`
- `python -m unittest tests.test_english_first_ai_reachability -v`
- `python -m unittest tests.test_language_runtime_dynamic_english_first -v`
- `python -m unittest tests.test_p4ab_structured_followup_regression -v`
- `python -m unittest tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation -v`
- `python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v`
- `python -m unittest tests.test_model_selection_config tests.test_model_status_route tests.test_provider_health_circuit_breaker -v`
- `python -m unittest discover tests`

## Full Test Result

Final full discovery result: `Ran 950 tests in 318.396s - OK`.

## Remaining Limitations

- `ollama list` is unavailable in this PowerShell environment, although tests reached the local Ollama HTTP endpoint.
- The worktree contains many unrelated pre-existing changes outside this fix; they were not modified or staged for this task.
