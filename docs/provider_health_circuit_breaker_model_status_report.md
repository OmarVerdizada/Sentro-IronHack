# Provider Health Circuit Breaker + Model Status Route

Branch: `copilotv2` (main untouched, no push). Backend-only, local-only. No new
dependencies, no cloud/external APIs, no runtime tools. Zero new provider
behaviour — the change only *prevents* provider calls when the model is down.

## Root cause

`call_ollama` (the single Ollama entry point) had no memory of failures. When the
local model crashed (HTTP 500 / CUDA / `llama-server process has terminated`),
every subsequent provider-dependent message issued a fresh `/api/chat` POST that
crashed again, spamming HTTP 500. A compliment like `zorsan` (not in the praise
patterns) also fell through to provider-final and hit the crash. Nothing let the
Copilot answer "is the model working?" from known state without pinging the
crashed model.

## Provider health state (`backend/copilot/provider_health.py`, new)

Process-local, thread-safe breaker tracking `provider_status`
(healthy|unhealthy|unknown), `circuit_state` (closed|open|half_open),
`last_failure_time`, `last_success_time`, `last_error_type`,
`last_error_message_safe` (redacted, ≤160 chars), `failure_count`, and
`cooldown_until`. No raw prompts or secrets are stored.

- **Crash detection** (`is_crash_error`): HTTP 500, `llama-server process has
  terminated`, CUDA, `shared object initialization failed`, connection refused,
  timeout, Ollama unavailable, and the `OLLAMA_*` error codes.
- **classify_error** → `ollama_cuda_or_server_crash` / `ollama_timeout` /
  `ollama_unreachable` / `provider_error`.
- **Cooldown**: `COPILOT_PROVIDER_COOLDOWN_SECONDS` (default 60s). One crash opens
  the circuit (`_FAILURE_OPEN_THRESHOLD = 1`).
- **allow_provider_call()** → closed: allow; open within cooldown: deny
  (`circuit_open`); open past cooldown: transition to `half_open` and allow one
  probe. A success closes the circuit; a failure re-opens it.

## Crash detection wiring (`llm_client.py`)

`call_ollama` now: (1) refuses to issue the HTTP call when
`allow_provider_call()` is False (raises `PROVIDER_CIRCUIT_OPEN`, no network);
(2) `record_failure(...)` on ConnectError / Timeout / HTTP 500 / HTTP error;
(3) `record_success()` on a good response. Because every provider role (planner,
final, arbiter, verbalizer, translator) funnels through `call_ollama`, all of
them respect the breaker automatically.

## Service integration (`service.py`)

- **Model status route** (deterministic, zero-provider): `is_model_status_question`
  intercepts `model işləmir?`, `model niyə cavab vermir?`, `ollama işləyir?`,
  `ollama status`, `model status`, `provider status`, `AI model down?`, etc.
  *before* dispatch and answers from the breaker snapshot (never pings the model).
  Open/unhealthy → "Model hazırda cavab vermir …"; healthy/unknown → "Model üçün
  son qeydə alınmış kritik xəta yoxdur …". `task_type=model_status`,
  `route_id=model_status`, provider counts 0. (English "Ollama is running."
  statement still routes to the existing `ollama_status_meta` handler.)
- **Provider-down fallback**: before the general no-evidence provider path, if the
  circuit is open, return the deterministic "Model hazırda cavab vermir, ona görə
  bu tip sərbəst sualı generasiya edə bilmirəm …" answer with
  `provider_skip_reason=circuit_open` — no `call_ollama`, no HTTP.
- **Planner gate**: while the circuit is open, `planner_required` is forced False,
  so the AI planner is not attempted during cooldown. Deterministic
  count/list/severity/scan-delta/fix-now routes are unaffected.

## Compliment fastpath additions

`zorsan`, `supersən`, `bravo`, `bomba kimisən`, `möhtəşəmsən`, `mükəmməlsən`,
`mükəmməl`, `çox yaxşısan`, `great`, `nice`, `good job`, `molodes` were added to
the existing zero-provider praise path (`situation_classifier` social.praise +
`az_canned` praise family) — the same pipeline that already handled
`çox ağıllısan`/`super`. `nice` was moved from `casual_reaction` to `praise`. This
keeps the existing social fast-verbalizer flow intact (no parallel path added).
All compliments are zero-provider even when the model is healthy.

## Audit metadata

`provider_health_status`, `provider_circuit_state`, `provider_circuit_open`,
`provider_skip_reason`, `provider_last_error_type`, `provider_last_error_message_safe`,
`provider_failure_count`, `provider_cooldown_remaining_ms` were allow-listed in
`audit.py` so they persist to the interaction detail. Error messages are redacted
and truncated.

## Files changed

- `backend/copilot/provider_health.py` — new circuit breaker + model-status detector.
- `backend/copilot/llm_client.py` — breaker guard + success/failure recording.
- `backend/copilot/service.py` — model-status route, provider-down fallback,
  open-circuit planner gate, answer constants.
- `backend/copilot/situation_classifier.py` — extra praise tokens; `nice`→praise.
- `backend/copilot/az_canned.py` — extra praise patterns.
- `backend/copilot/audit.py` — allow-list provider-health + P3 polish keys.
- `tests/test_provider_health_circuit_breaker.py`,
  `tests/test_model_status_route.py`,
  `tests/test_compliment_fastpath_model_down.py` — new (16 tests).

## Commands run

- `python -m compileall backend/copilot` → OK
- `python -m unittest tests.test_provider_health_circuit_breaker tests.test_model_status_route tests.test_compliment_fastpath_model_down` → OK (16)
- P0/P1/P2/P3, route dispatcher, golden, zero-provider, small-talk, fast-verbalizer,
  ollama-status suites → OK
- `python -m unittest discover tests` → **Ran 863 tests, OK** (847 prior + 16 new)

## Remaining limitations

- The breaker is in-memory per process (resets on restart; not shared across
  workers) — sufficient for the single-process local-first design.
- Half-open probing relies on the next real provider-dependent request; there is
  no background health poll.
- The circuit opens on the first matching crash (threshold 1) to stop 500-spam
  immediately; a transient one-off error therefore triggers a 60s cooldown before
  a half-open retry.
