# AI-Assisted Language Understanding Upgrade

## What Was Broken

The Copilot handled many clean English and Azerbaijani prompts, but noisy Azerbaijani was fragile. ASCII Azerbaijani, informal filler words, incomplete language-preference phrases, and small typos could miss deterministic routes and fall into generic or evidence-backed DSPM paths.

Examples fixed:

- `sen ne isler gore bilirsen qaa`
- `sən nə işlər görə bilirsən qa`
- `mənə niyə azərbaycan dilind`
- `qaqa kritk alertleri goster ve nece duzeltmeliyem de`

## Why Keywords Were Not Enough

Exact phrase matching loses the user's intent when words are transliterated, misspelled, or mixed with slang. The older flow normalized text into one string and then routed from that string. The new flow keeps structured candidates and scores before choosing a route.

## New Pipeline

`backend/copilot/language_understanding.py` now produces a `LanguageUnderstandingResult` with:

- language candidates
- normalized text
- canonical text candidates
- cleaned routing text
- removed fillers
- controlled typo corrections
- intent candidates
- best intent and confidence
- evidence requirement
- response language

The existing `language.py` remains the public adapter and maps the richer result into the existing `LanguageIntent` shape.

## Transliteration And Typo Handling

The layer understands Azerbaijani written with or without Azerbaijani letters. It canonicalizes common forms such as `sen`, `ne`, `isler`, `gore`, `bilirsen`, `tapinti`, `goster`, `duzeltmeliyem`, `azerbaycan`, and incomplete `dilind`.

Typo correction is intentionally bounded to controlled intent vocabulary. For example, `kritk` can become `kritik`, but arbitrary user text is not rewritten.

## Slang And Fillers

Informal address words such as `qaqa`, `qaq`, `qaa`, `qa`, `qardas`, `brat`, `aga`, `dostum`, and `bro` are removed only from routing text. The original message is preserved.

## Intent Scoring

The scorer produces candidates for capability, language preference/complaint, previous-answer clarification, findings list, list plus remediation, remediation, report generation, compliance mapping, and unsupported/unclear.

Language preference and complaint intents are prioritized over DSPM evidence routes when the message mentions Azerbaijani language handling.

## AI Helper Fallback

Low-confidence messages may use a bounded local Ollama JSON classifier through `classify_with_ai_helper`. It does not answer the user and does not receive DSPM evidence. Unit tests mock this path, so real Ollama is not required.

## Response Language Policy

Current-message language wins. Azerbaijani deterministic capability and language-preference responses stay Azerbaijani and avoid provider calls. If Azerbaijani translation quality fails, the translator now returns a safe Azerbaijani fallback instead of exposing broken Azerbaijani or English.

## Russian Support Status

Russian support is graceful only. Cyrillic Russian can be detected and is not routed to DSPM evidence by default. Full Russian translation is not implemented.

## Tests Added

`tests/test_language_understanding_ai_assisted.py` covers:

- ASCII Azerbaijani capability with slang
- Unicode Azerbaijani capability with slang
- incomplete Azerbaijani language complaint/preference
- ASCII Azerbaijani DSPM list request
- typo-tolerant list plus remediation
- previous-answer clarification
- English capability
- no overmatching for English terms
- mocked AI-helper JSON fallback
- broken Azerbaijani translation blocking
- Russian greeting safe handling

`tests/test_language_final_fixes.py` adds final regression coverage for:

- zero-provider `necəsən` and `necesen`
- status variants such as `özün necəsən`, `nə var nə yox`, `netersen`, and `nece gedir`
- slang capability prompts such as `sen ne isler gore bilirsen qaa`
- incomplete Azerbaijani language complaint routing
- noisy critical-alert plus remediation prompts
- Cyrillic/mojibake Russian unsupported-language fast response
- translator bad-output blocking and safe Azerbaijani fallback
- English DSPM no-overmatching checks

## Deferred Items

- More phrasebook coverage for longer Azerbaijani report/export responses.
- More production telemetry around low-confidence helper usage.
- Optional Russian canned responses if product scope expands.
