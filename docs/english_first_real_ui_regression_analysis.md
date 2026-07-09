# English-First Real UI Regression Analysis

## Root Cause

The real failure was not an Azerbaijani phrase gap. The backend treated `selected_language="az"` as authoritative even when it was stale or legacy state and the current user message was clear English or an explicit English instruction.

The first layer where English became Azerbaijani was `backend/copilot/language_runtime.py::decide_language()`: live request/session `selected_language` won before explicit current-turn language instructions and before current-turn detection.

## Why Previous Tests Passed

Previous backend tests mostly exercised requests without the real stale frontend-style `selected_language` payload. That bypassed the path where legacy `selected_language="az"` overrode `hello`, `speak english`, and English capability/status messages.

Some older tests also encoded the old behavior as expected output: English messages in golden transcripts still expected Azerbaijani when a transcript-level language was set to `az`.

## Frontend Payload Findings

`frontend/app.js` already had the visible selector removed and defines `COPILOT_DEFAULT_LANGUAGE = null`. The payload only attaches `selected_language` if `currentCopilotLanguage()` returns a truthy value.

No frontend code change was required. The backend still needed to ignore legacy/stale selected-language values because old sessions or old UI clients can send them.

## Backend Priority Findings

The fixed backend priority is:

1. explicit language instruction in the current message
2. clear current-turn language detection
3. real explicit UI selection marked by `selected_language_source="explicit_user_selection"`
4. persisted explicit selector only when it was stored as explicit
5. short ambiguous inheritance
6. English default

Legacy/absent `selected_language` no longer overrides current English.

## Controlled Verbalizer Reachability Findings

Safe natural routes now keep the `ResponseBrainmap -> Controlled Natural Verbalizer -> validation -> final answer` path reachable when the provider is healthy. Tests assert `controlled_verbalizer_allowed=true`, `controlled_verbalizer_called=true`, and `provider_final_called=false` for social/capability/language-complaint routes.

When the verbalizer is unhealthy, fallback stays in `response_language`; English fallback cannot use Azerbaijani canned text.

## Azerbaijani Canned Leakage Findings

English-route validation rejects Azerbaijani canned fragments such as `Salam`, `Yenə Salam`, `hazıram`, `Dəstəklənir`, `Dəstəklənmir`, and `Azərbaycan dilində cavab verəcəyəm`.

Azerbaijani canned responses remain valid for Azerbaijani current input, but they are fallback-only for safe natural routes and are not used for English-route answers.
