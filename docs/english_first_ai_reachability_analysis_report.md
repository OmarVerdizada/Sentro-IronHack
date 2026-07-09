# English-First AI Reachability — Analysis

## Root causes found

The reported transcript ("Hello" → "Salam!", capability → Azerbaijani
supported/unsupported, "Why u speaking at azerbaijani?" → Azerbaijani) had three
independent root causes. The language-decision runtime itself was already
English-first for the no-selector path; the failures came from around it.

1. **Frontend forced Azerbaijani on every request.**
   `frontend/app.js` hardcoded `COPILOT_DEFAULT_LANGUAGE = "az"` and sent
   `selected_language: "az"` on every chat call, even though the visible language
   selector had been removed. The backend correctly treats a live UI selector as
   authoritative, so every English message arrived tagged "az" and was answered
   in Azerbaijani. This single default is why "Hello" became "Salam!".
   Reproduced exactly: `handle_chat("Hello", …, selected_language="az")` →
   "Salam! DSPM riskləri…"; the same call with no selector → English.

2. **Capability answer was a verbose "Supported/Unsupported" dump.**
   `capability_registry.render_capabilities()` always returned two sections,
   including internal backend/export/model limitations, in the response language.
   With the az selector this produced the "Dəstəklənir/Dəstəklənmir" block.

3. **"Why are you speaking Azerbaijani?" was not detected as a language
   complaint.** `language_service.detect_language_complaint()` required an
   English reference plus a mismatch verb, so a grievance about the assistant
   *speaking Azerbaijani* fell through to the ambiguous/general route (and, with
   the provider down, to a generic fallback).

Secondary issue found and fixed:

4. **`conversation_polish` hardcoded `render_capabilities("az")`** in its
   capability-social recovery branch, which could inject Azerbaijani capability
   text into a non-Azerbaijani answer.

## Azerbaijani priority locations

- `frontend/app.js` `COPILOT_DEFAULT_LANGUAGE = "az"` (primary cause) — removed.
- `conversation_polish.py` `render_capabilities("az")` hardcode — now uses the
  response language.
- (Already English-first from the prior language-runtime work: `decide_language`
  default English, `language_service.resolve_language` default English,
  English social/capability/meta fallback variants, English leakage validation.)

## Where English was converted / overridden

The backend did **not** convert English to Azerbaijani. The override was the live
`selected_language="az"` coming from the frontend, which is authoritative by
design (a genuine user selection must be honored). Because that "az" was a
hardcoded dev default rather than a real user choice, the fix is to stop sending
it and let the backend detect the current-message language.

## Where canned responses bypassed AI

- The language-complaint route returns a deterministic acknowledgement (not
  verbalized) — acceptable, and now correctly English for English input.
- Social/capability/status routes already go ResponseBrainmap → controlled
  verbalizer → validation → answer when the provider is healthy; the canned
  variants are the B-plan used only on timeout / unhealthy / error / validation
  failure. Verified via a healthy-provider test asserting
  `controlled_verbalizer_called=true`, `provider_final_called=false`.

## Controlled verbalizer reachability

`CONTROLLED_VERBALIZER_DEFAULT_ENABLED = True`. For safe natural routes the
verbalizer is the primary path when `provider_health` is "healthy" and the
circuit is closed; otherwise the deterministic, now language-correct fallback
runs. No change was needed to the reachability design — only the language and
capability content around it.

## Language decision changes

None to the core policy (it was already: explicit instruction → clear
current-turn detection → previous lock → inherit previous → English default).
The frontend change means the runtime now actually receives detection-eligible
requests instead of a forced "az" selector.

## Fallback changes

Fallback variants remain language-aware (English for English routes). The
capability fallback is now concise and positive by default; the verbose
supported/unsupported breakdown is emitted only when the user explicitly asks
about limitations. English-route validation continues to block Azerbaijani
canned fragments.
