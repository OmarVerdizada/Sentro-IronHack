# Language Runtime — General Architecture

## Overview

The Copilot now resolves the answer language through a single, dynamic
decision runtime instead of a hard Azerbaijani default. The runtime is
English-stable and multilingual-ready: it detects the language of the current
user message and answers in that language, while keeping Azerbaijani (and
Russian) fully supported.

Core module:

```
backend/copilot/language_runtime.py  ->  LanguageDecision, decide_language()
```

`decide_language()` returns an immutable `LanguageDecision` with safe metadata:

```
input_language        detected language of the current message (az|en|ru|unknown)
response_language      language the answer must be written in (az|en|ru)
confidence             detection/decision confidence
source                 how the language was chosen
inherit_from_previous  whether the previous turn's language was reused
explicit_user_override whether the user explicitly asked for a language
reason                 short machine-readable reason code
```

## Current-turn language policy

Resolution order (first match wins):

1. **Live UI selector** (`selected_language` on this request) — authoritative
   (`source=ui_selector`).
2. **Persisted UI selection** in the session — survives across turns
   (`source=session`).
3. **Explicit in-message instruction** — imperative "answer in English" /
   "Azərbaycanca cavab ver" (`source=explicit_user_override`). Mere mentions of
   a language name and capability questions ("can you speak Azerbaijani?") are
   **not** treated as switches.
4. **Clear current-turn detection** — a confidently detected language beats any
   inherited/previous language (`source=current_turn`).
5. **Persisted explicit lock** from a prior turn, for ambiguous input
   (`source=previous_lock`).
6. **Inheritance** — ambiguous short input reuses the previous response language
   (`source=previous_turn_fallback`).
7. **English default** — unknown fresh-session input defaults to English
   (`source=default_english`), never Azerbaijani.

The decisive rule: **a clear current-turn language always beats the previous
session/inherited language.** A short, ambiguous message inherits the previous
language only when the current turn has no clear language.

## English-first unknown default

When the message cannot be classified and there is no prior language to inherit,
the runtime returns English. This replaces the previous behavior where any
unresolved message fell back to Azerbaijani.

## How Azerbaijani remains supported

Azerbaijani is one supported language, not the global default. Clear Azerbaijani
input (`salam`, `necəsən`, `nə edə bilirsən?`, `sağ ol`, `zorsan`, full AZ
sentences) resolves to Azerbaijani through the same detection path, and all
Azerbaijani renderers, canned fallbacks, quality checks, and the AZ verbalizer
branch are unchanged.

## Short follow-up inheritance policy

- After an English answer, a bare `what?` / `???` stays English.
- After an Azerbaijani answer, a bare `???` inherits Azerbaijani.
- A clearly-Azerbaijani follow-up such as `nə?` is detected as Azerbaijani and
  does **not** inherit a previous English turn (current-turn wins).

## Affected layers

- `language_runtime.py` — new decision runtime.
- `service.py` — resolves the turn language via the runtime; threads the
  decision into audit and the brainmap.
- `response_brainmap.py` — brainmap carries the language decision
  (`brainmap_language`, `brainmap_response_language`, `brainmap_language_source`,
  `brainmap_language_confidence`); language is always the resolved response
  language.
- `controlled_verbalizer.py` — takes the language from the brainmap (it never
  decides language itself); English/Russian prompt rules and English social /
  capability / assistant-meta fallback variants added.
- `language_service.py` — English/Russian routes now block Azerbaijani canned
  leakage; unused `resolve_language` default corrected to English.
- `language.py` / `language_detector.py` — detection word lists extended with
  common English social/meta/model-status tokens and explicit English switch
  phrases; a few Azerbaijani slang tokens added.

## Remaining risks

- Detection is deterministic and word-list based; very short, unseen slang in a
  fresh session with no prior language falls back to English (by design).
- A UI language selection remains authoritative and intentionally overrides
  current-turn detection; this matches the product contract that the selector is
  the user's explicit choice.
- The English-leakage guard is high-precision (targets Azerbaijani canned
  fragments and distinctly-Azerbaijani letters); exotic legitimate content with
  Azerbaijani diacritics in two or more words could trip it, but this does not
  occur in DSPM answer text.
