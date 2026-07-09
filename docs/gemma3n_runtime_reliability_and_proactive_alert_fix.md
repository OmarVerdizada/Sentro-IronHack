# Gemma3n Runtime Reliability and Proactive Alert Fix

Date: 2026-07-02

## What Changed

- Added a cached Ollama model-health probe that checks daemon reachability, model metadata, and a tiny generation call.
- Added deterministic routing for proactive risk alert requests and Ollama status/meta questions.
- Kept structured DSPM routes independent from the LLM provider, so counts, lists, comparisons, posture-style summaries, and proactive dashboard summaries can still work when gemma3n is unhealthy.
- Replaced visible provider/translation failure text with localized safe templates for Azerbaijani, English, and Russian.
- Blocked the old Azerbaijani translation fallback prefix from becoming a visible chat answer.

## Runtime Contract

The Copilot treats these as separate states:

- Ollama daemon reachable.
- Selected model installed.
- Selected model can actually generate a response.

`ollama list` or a reachable daemon is not enough to mark Copilot generation healthy. The backend now performs a tiny `/api/generate` probe for the configured model.

## Proactive Alert Behavior

Proactive risk alerts are currently dashboard summaries, not external notifications.

The backend:

- Reads the latest scan report and previous scan when available.
- Computes severity counts and deltas deterministically.
- Summarizes top risk types from stored findings.
- Does not call Ollama for this route.
- Does not claim that email, Slack, or push notifications were sent.

## Local-First Behavior

Ollama remains the default provider for narrative answers. No remote provider was added. Structured DSPM answers continue to use local backend data as the source of truth.

## Regression Coverage

Key tests:

- `tests/test_gemma3n_provider_health.py`
- `tests/test_proactive_alert_workflow.py`
- `tests/test_provider_failure_localized_fallback.py`
- `tests/test_language_lock_no_bad_prefix.py`
- `tests/test_ollama_status_meta_handling.py`

