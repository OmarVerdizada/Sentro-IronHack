# Gemma3n e4b Copilot Language Selector Integration

## Runtime Model

- Default local Ollama model: `gemma3n:e4b`
- Model profile marker: `gemma3n_e4b`
- Default timeout: `35` seconds
- Default token budget: `512`
- Normal Copilot calls keep `think: false`

The Copilot remains local-first and offline by default. No remote AI provider or external API was added.

## Language Selector Contract

The Copilot chat request accepts:

```json
{
  "message": "how many critical alerts?",
  "selected_language": "az"
}
```

Supported values are `az`, `en`, and `ru`.

The frontend selector defaults to Azerbaijani and persists the user's choice in local storage under `dspm_copilot_language`.

## Backend Flow

1. Load conversation session context.
2. Resolve selected language from the UI selector first, then session language, then current-message routing.
3. Save `selected_language`, `response_language`, and `language_source` in session context.
4. Override deterministic route language before structured queries/tools run.
5. Use deterministic renderers for count, list, capability, complaint, and posture-score answers where possible.
6. Use Ollama only for bounded narrative paths, with prompt language set to English or Russian when selected. Azerbaijani still uses the existing deterministic/translation-safe path.
7. Audit records selected language, response language, language source, model name, model profile, and validation status.

## Frontend

The Copilot widget now includes a compact response-language selector:

- `Azərbaycan`
- `English`
- `Русский`

Every `/api/v1/copilot/chat` request includes `selected_language`.

## Tests

Relevant regression coverage:

```powershell
python -m unittest tests.test_gemma3n_model_profile tests.test_gemma3n_e4b_fast_profile tests.test_chat_language_selector_backend tests.test_multilingual_response_language_lock tests.test_frontend_language_selector -v
```
