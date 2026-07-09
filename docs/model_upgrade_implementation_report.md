# Model Upgrade Implementation Report — DSPM AI Copilot

Date: 2026-07-08 · Branch: `copilotv2` · Companion: `docs/model_upgrade_benchmark_report.md`

## Decision

**Strategy A — keep `gemma3n:e4b` as the primary model. No runtime default
change.** The benchmark shows the installed alternatives are either slower with
dangerous latency tails (llama3.1:8b) or weaker on English/instruction-following
(phi4-mini), with no measurable intelligence gain, and worse structured-output
behavior under the app's tight token budgets. Per the task's decision rules,
none of the "switch the default" conditions were met.

Because the recommended default does not change, **no runtime/config code was
changed.** The change set is additive: benchmark tooling, a decision-locking
test, and the two reports.

## Files inspected

- `backend/copilot/llm_client.py` — provider path, `call_ollama` (think=False,
  json mode), `SUPPORTED_MODEL_PROFILES`, `TASK_TOKEN_BUDGETS`
  (`classification=32`), `model_metadata()`.
- `backend/copilot/situation_arbiter.py` — real arbiter call uses
  `json_mode=True`, `max_tokens=180`, `/no_think`.
- `backend/copilot/planner.py` — planner classification call uses
  `json_mode=True`, `task_type="classification"` (32-token budget).
- `backend/copilot/controlled_verbalizer.py` — routes through `call_ollama`
  (no hardcoded model).
- `tests/test_model_selection_config.py`, `tests/test_gemma3n_model_profile.py`,
  `.env.example` — existing model config surface.

## Files changed / added

```
tools/model_intelligence_benchmark.py   (new) 25-item, 7-group direct benchmark;
                                         intelligence scored separately from speed
tools/model_integrated_benchmark.py      (new) 7-turn transcript through handle_chat
                                         per model; captures route/language/verbalizer/
                                         provider_final/fallback/latency
tests/test_model_upgrade_config.py       (new) locks strategy A into config invariants
docs/model_upgrade_benchmark_report.md   (new) benchmark method, results, decision
docs/model_upgrade_implementation_report.md (new) this file
docs/_model_benchmark_raw.json           (new) raw direct results + scores (evidence)
docs/_model_integrated_raw.json          (new) raw integrated results (evidence)
```

No `backend/` runtime file was modified. No model default changed. Env override
(`OLLAMA_MODEL` / `OLLAMA_MODEL_PROFILE`) is preserved and unchanged.

## Config changes made or deferred

- **Made:** none to runtime config. `gemma3n:e4b` remains the env default.
- **Deferred (documented recommendation):**
  1. **Split strategy (phi4-mini as fast_arbiter).** Not implemented — the
     runtime has no role-specific model env var (verbalizer vs arbiter both go
     through the single `OLLAMA_MODEL`). Adding one is out of scope for a
     benchmark task and unjustified while gemma3n serves both roles well.
     `phi4_mini` already carries `role: "fast_arbiter"` in the profile registry
     for a future split.
  2. **Planner classification token budget.** The 32-token `classification`
     budget truncates verbose-model JSON (llama3.1, phi4-mini). gemma3n is
     compact and unaffected, so no change is required today; if an operator ever
     switches to a verbose model, raise this budget (~96–128 tokens) first.
     Recorded as a risk, not changed.

## Tests added / updated

- Added `tests/test_model_upgrade_config.py` (6 tests): primary stays
  gemma3n:e4b; all three benchmarked candidates registered; exactly one
  recommended default and it is gemma3n; llama3.1/phi4-mini registered but
  non-default (phi4-mini = fast_arbiter); verbalizer has no hardcoded model;
  no reasoning/CoT model is the recommended default.
- No existing test needed updating (no runtime behavior changed).

## Commands run

```
ollama --version ; ollama list ; ollama show {gemma3n:e4b,llama3.1:8b,phi4-mini}
python tools/model_intelligence_benchmark.py --repeats 2
python tools/model_integrated_benchmark.py
# focused JSON re-test at the arbiter's real 180-token budget (all 3 valid 4/4)
python -m compileall backend/copilot tools
python -m unittest tests.test_model_upgrade_config tests.test_model_selection_config \
    tests.test_gemma3n_model_profile tests.test_model_status_route
python -m unittest tests.test_language_runtime_dynamic_english_first \
    tests.test_p4ab_structured_followup_regression \
    tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback \
    tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation
python -m unittest discover tests
```

## Full test result

- Model config bundle: 22 tests, OK.
- Language runtime + P4AB/P4B verbalizer bundle: 40 tests, OK.
- Full discovery `python -m unittest discover tests`: **Ran 974 tests — OK**
  (968 prior + 6 new `test_model_upgrade_config` tests; no runtime code changed).

## Remaining limitations

- Benchmark scoring is automated/heuristic (regex signals for CoT, invention,
  language). It is deterministic and reproducible but coarser than human review;
  sample outputs are stored in the raw JSON for manual audit.
- Semantic JSON-label correctness was tested zero-shot (no taxonomy in the
  prompt), so it measures format reliability and flag correctness, not the
  in-app arbiter's full accuracy (which gets the taxonomy + few-shot). This is
  equal across models and not a differentiator.
- Latency depends on machine load and model residency; cold reloads inflate the
  first heavy call per model (visible in the integrated `is the model working?`
  tail). Warm direct-benchmark medians are the speed reference.
- The split strategy and the planner token-budget bump are documented but not
  implemented, by design.
- No push performed; `main` not touched.
