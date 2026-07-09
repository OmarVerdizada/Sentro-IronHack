# Model Selection Implementation Report

## Decision

Keep `gemma3n:e4b` as the active local model (single-model strategy: controlled
verbalizer + situation arbiter). It is the only installed, Ollama-verified model
and passed every product benchmark. No model was pulled and the runtime default
was **not** changed — the selected model is already the configured default.
Upgrade paths (`llama3.1:8b`, `phi4-mini`, `gemma3:12b-it-q4_K_M`) are documented
but deferred pending an approved `ollama pull`.

## Config files inspected

```
backend/copilot/llm_client.py        OLLAMA_MODEL / OLLAMA_MODEL_PROFILE (single source, env-driven); think=False on every call
backend/copilot/provider_health.py   circuit breaker + snapshot() diagnostics
backend/copilot/service.py           model-status route audit; call path
backend/copilot/controlled_verbalizer.py  routes through call_ollama (no hardcoded model)
backend/copilot/response_brainmap.py verbalization contract (language comes from decision)
backend/copilot/audit.py             already emits model_name / model_profile
backend/copilot/router.py            status exposes model=OLLAMA_MODEL
.env.example                         OLLAMA_MODEL / OLLAMA_MODEL_PROFILE documented
```

The model name has a single source of truth: `OLLAMA_MODEL` (env override), read
at import in `llm_client.py` and imported everywhere else. Chain-of-thought is
suppressed centrally (`think: False` on every generate/chat call).

## Files changed

```
backend/copilot/llm_client.py   add SUPPORTED_MODEL_PROFILES registry + model_metadata()
backend/copilot/service.py      import llm_client; add model_metadata() to model-status audit
.env.example                    document evaluated alternatives + pull commands (default unchanged)
tests/test_model_selection_config.py   new tests
docs/model_selection_analysis_report.md        new
docs/model_selection_implementation_report.md  new
```

No runtime behavior was changed. The additions are descriptive metadata and
diagnostics only.

## Runtime default behavior

- Default model: `gemma3n:e4b` (profile `gemma3n_e4b`), unchanged.
- Every call sends `think: False` → no visible chain-of-thought.
- Provider-health circuit breaker and the 3 s controlled-verbalizer fallback are
  untouched; the model is never on the critical correctness path.
- `model_metadata()` reports the active model, profile, role, param class, and
  the safe flags `model_suppresses_cot` / `model_supports_json_mode`. It exposes
  no host, key, prompt, or sensitive value. It now appears in the deterministic,
  zero-provider model-status route's audit detail.

## Environment override behavior

- `OLLAMA_MODEL` / `OLLAMA_MODEL_PROFILE` continue to override the default via env
  (read at import). Switching models is a config-only change: pull the model,
  set the two env vars, restart. If the configured model is missing, the existing
  `MODEL_NOT_FOUND` path already surfaces the exact `ollama pull …` command and
  the circuit breaker/fallback keep the app responsive.

## Tests added / updated

`tests/test_model_selection_config.py` (9 tests, no server required):

1. default model is `gemma3n:e4b`;
2. env override works (verified in an isolated subprocess so the shared module is
   not mutated);
3. `model_metadata()` exposes the active model safely and leaks no host/keys;
4. exactly one profile is the recommended default and it is Ollama-verified;
5. no reasoning/CoT model (`deepseek-r1`) is a recommended default;
6. provider health check targets the configured model;
7. `check_ollama_model()` reports the configured model;
8. controlled verbalizer routes through `call_ollama` with no hardcoded model
   name;
9. no hardcoded Azerbaijani-only model behavior.

## Commands run

```bash
git status ; git branch --show-current ; git log --oneline -8
ollama --version ; ollama list ; ollama show gemma3n:e4b
python <scratchpad benchmark against gemma3n:e4b via call_ollama>
python -m compileall backend/copilot
python -m unittest tests.test_model_selection_config
python -m unittest tests.test_language_runtime_dynamic_english_first \
  tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback \
  tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation \
  tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage \
  tests.test_p4a_brainmap_provider_policy tests.test_p4ab_structured_followup_regression \
  tests.test_provider_health_circuit_breaker tests.test_model_status_route
python -m unittest discover tests
```

## Full test result

- `python -m unittest tests.test_model_selection_config` — 9 tests, OK.
- Targeted regression bundle (model config + language runtime + P4A + P4B +
  P4AB + provider health + model status) — 67 tests, OK.
- `python -m unittest discover tests` — **Ran 929 tests, OK (0 failures)**
  (920 prior + 9 new model-selection tests).

## Remaining limitations

- Only one model is installed, so only `gemma3n:e4b` was benchmarked end-to-end;
  the upgrade candidates are scored from verified capabilities/specs, not local
  runs.
- Switching to an upgrade requires an operator-approved `ollama pull` and an env
  change; it is intentionally not automated.
- A two-model (verbalizer + arbiter) split is supported by config but not wired
  as a runtime feature, since it is not currently justified.
