# Ollama Gemma3n Troubleshooting on Windows

Date: 2026-07-02

## Quick Checks

Run these in PowerShell:

```powershell
ollama list
ollama show gemma3n:e4b
ollama run gemma3n:e4b "OK"
```

The first two commands only prove that Ollama can see the model. The third command is the important generation check.

## Common States

- `daemon_unreachable`: Ollama is not reachable at `OLLAMA_HOST`.
- `model_missing`: the configured model name is not installed.
- `model_timeout`: Ollama is reachable, but the model did not answer the health probe in time.
- `model_500`: Ollama returned a server error while checking the model.
- `model_crashed`: the generation call failed with a crash-like server error, including CUDA or terminated llama-server messages.
- `healthy`: daemon, model metadata, and tiny generation all succeeded.

## Environment Variables

Relevant local settings:

```powershell
$env:OLLAMA_HOST="http://localhost:11434"
$env:OLLAMA_MODEL="gemma3n:e4b"
$env:OLLAMA_MODEL_HEALTH_TIMEOUT="5"
$env:OLLAMA_MODEL_HEALTH_TTL_SECONDS="45"
```

## Expected Copilot Behavior

If the model is unhealthy, the Copilot should not expose stack traces, CUDA errors, or translation-failure messages to users.

It should still answer deterministic dashboard questions such as:

- finding counts
- critical/high finding lists
- scan comparison
- proactive risk alert summary
- Ollama status/meta questions

Narrative model-dependent answers should fall back to a localized safe message.

