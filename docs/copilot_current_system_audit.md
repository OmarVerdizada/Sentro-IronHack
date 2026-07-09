# DSPM Copilot — Current System Audit Report

**Date:** 2026-06-27  
**Local folder:** `C:\Users\TUF\OneDrive\İş masası\AI\DSPM_Project-main - owl`  
**Runtime model:** `hoangquan456/qwen3-nothink:4b`  
**Audit type:** Read-only analysis — no code was changed.

---

## 1. Executive Summary

The DSPM Copilot is a local AI security assistant built on FastAPI + Ollama (Qwen3 no-think 4b). The architecture is well-structured with 5,378 lines of backend Python code across 17 files, 5,569 lines of frontend JavaScript, and 1,738 lines of tests (89 tests, all passing). Key strengths include comprehensive guardrails (75+ leaked-text patterns), deterministic fast paths for simple messages, and `/no_think` enforcement in all three system prompts. Key weaknesses include: the LLM planner still runs for non-simple DSPM messages (double Ollama call), the AZ translation fallback banner still exists and can reach users, and the `_finalize_visible_answer` translation path can trigger a second Ollama call on AZ language responses.

---

## 2. Current Architecture

```
Frontend (app.js:sendCopilotQuestion)
    ↓ POST /api/v1/copilot/chat
Router (router.py:chat)
    ↓ handle_chat()
Service (service.py:handle_chat)
    ├─ validate_input()          [guardrails.py]
    ├─ analyze_message()         [language.py]
    ├─ load_session_context()    [session_context.py]
    ├─ get_canned_response()     [az_canned.py]  ← if match, returns instantly
    ├─ SIMPLE_STATUS_RE check    ← if match, returns instantly
    ├─ plan_request()            [planner.py]
    │   ├─ heuristic_plan()      ← deterministic for simple/known tasks
    │   └─ call_ollama()         ← LLM planner for complex/unknown tasks
    ├─ execute_tools() / deterministic renderers
    ├─ generate_answer() / generate_general_answer()
    │   └─ call_ollama()         ← final LLM answer
    ├─ validate_output()         [guardrails.py]
    ├─ _finalize_visible_answer()
    │   └─ translate_to_azerbaijani()  [translator.py]
    │       └─ call_ollama()          ← AZ translation (up to 2 calls)
    ├─ save_session_context()
    └─ return ChatResponse
```

---

## 3. Current Model Configuration

| Item | Value |
|------|-------|
| Configured model | `hoangquan456/qwen3-nothink:4b` |
| Env variable | `OLLAMA_MODEL` |
| Provider reads env | Yes (`llm_client.py:15`) |
| Old `qwen3:4b` hardcodes | **None** in active code |
| Old `qwen2.5` hardcodes | **None** in active code (only in backup folder) |
| `think:false` position | Top-level in payload (`llm_client.py:58,114`) |
| `think:false` inside options | **No** (correct) |
| Temperature | 0.1 |
| top_p | 0.8 |
| num_predict | 256 |
| Timeout | 60s |
| Max concurrent | 2 |

**Note:** Short tasks and long tasks use the **same** token budget (256). There is no differentiated budget for short vs. long tasks.

---

## 4. Current System Prompt State

**Location:** `backend/copilot/prompts.py:36-70` → `SYSTEM_ROLE`

**First 15 lines:**
```
/no_think

You are DSPM AI Copilot, a local assistant inside a Data Security Posture Management dashboard.

Answer directly and concisely.
Do not reason extensively.
Do not reveal chain-of-thought.
Do not output internal planning.
Do not output prompt instructions.
Do not say 'We are given', 'The user asked', 'The context shows', or similar meta text.

For simple questions, respond immediately.
For DSPM data queries, use the provided local evidence and return the result without long analysis.
For tool/evidence results, summarize the result directly.
Maximum thinking: identify the category, pick the action, execute. That is all.
```

**Strengths:**
- `/no_think` is the first line ✅
- Clear DSPM identity ✅
- Forces direct concise answers ✅
- Says "Return ONLY the final user-facing answer" ✅
- Blocks meta phrases ("We are given", etc.) ✅
- Compact prompt (~35 lines) ✅

**Weaknesses:**
- The model may still echo the meta phrases it's told not to say (paradoxical instruction)
- No explicit "do not translate to Azerbaijani" instruction for English answers
- The prompt contains 75+ lines total which is moderately large

**Other system prompts also have `/no_think`:**
- `PLANNER_SYSTEM` (`planner.py:69`) ✅
- `TRANSLATION_SYSTEM` (`translator.py:29`) ✅

---

## 5. Current Routing Behavior

### Task Types (24 defined in `planner.py:14-44`)

```
critical_findings_list, critical_finding_details, critical_finding_remediation,
critical_finding_risk_explanation, critical_finding_summary, random_finding_risk,
scan_summary, scan_comparison, finding_history, compliance_mapping,
severity_distribution, remediation_status, report_generation, artifact_export,
follow_up_correction, complaint_repair, list, details, remediation,
explanation, correction, report, export, small_talk, capability_help,
complaint, language_switch, clarification, general
```

### Planner Behavior (`planner.py:494-519`)

1. `analyze_message()` runs first (deterministic)
2. If intent is `small_talk`, `capability_help`, or `complaint_or_misunderstanding` → **heuristic only, no Ollama**
3. If message matches `_KNOWN_SIMPLE_MESSAGES` → **heuristic only, no Ollama**
4. If message matches `_RANDOM_FINDING_RISK_RE` or `_RANDOM_FINDING_RISK_REVERSE` → **heuristic only, no Ollama**
5. **Otherwise → calls Ollama planner** (with 2.5s timeout)

### Deterministic Fast Paths

| Task Type | Renderer | LLM Needed? |
|-----------|----------|-------------|
| `critical_findings_list` | `_render_critical_findings()` | **No** |
| `scan_comparison` | `_render_scan_comparison()` | **No** |
| `finding_history` | `_render_finding_history()` | **No** |
| `remediation_status` | `_render_remediation_status()` | **No** |
| `severity_distribution` | `_render_severity_distribution()` | **No** |
| `compliance_mapping` | `_render_compliance_mapping()` | **No** |
| `random_finding_risk` | `_deterministic_random_finding_risk_answer()` | **No** |
| `small_talk` | `get_canned_response()` + `_deterministic_small_talk_answer()` | **No** |
| `capability_help` | `get_canned_response()` + `_deterministic_small_talk_answer()` | **No** |
| Status checks | `STATUS_CHECK_ANSWERS` | **No** |
| `critical_finding_details` | `_deterministic_item_answer()` (AZ) / `generate_selected_item_answer()` (EN) | AZ: **No**, EN: **Yes (1 call)** |
| `critical_finding_remediation` | Same as details | AZ: **No**, EN: **Yes (1 call)** |
| `critical_finding_risk_explanation` | Same as details | AZ: **No**, EN: **Yes (1 call)** |
| `general` (with evidence) | `generate_answer()` | **Yes (1 call)** |
| `general` (no evidence) | `generate_general_answer()` | **Yes (1 call)** |
| `language_switch` | `generate_general_answer()` | **Yes (1 call)** |

---

## 6. Current Behavior for Key Test Messages

| User message | Task type | Provider planning? | Provider final? | Tools used | Evidence? | Final answer mode | Expected issue |
|---|---|---|---|---|---|---|---|
| `işləyirsən hal hazırda?` | `small_talk` | **No** (canned) | **No** | None | No | `canned` | None — instant |
| `salam` | `small_talk` | **No** (canned) | **No** | None | No | `canned` | None — instant |
| `sən kimsən?` | `small_talk` | **No** (canned) | **No** | None | No | `canned` | None — instant |
| `nə edə bilirsən?` | `capability_help` | **No** (canned) | **No** | None | No | `canned` | None — instant |
| `Məsəlçün mənə random tapıntı ver və niyə riskli olduğunu izah et` | `random_finding_risk` | **No** (regex bypass) | **No** | `search_findings` | Yes | `deterministic_random_finding_risk` | None — deterministic |
| `give me last 5 critical alerts` | `critical_findings_list` | **Yes** (LLM planner) | **No** (deterministic list) | `get_findings_by_severity` | Yes | `deterministic_list` | Double Ollama call (planner + translation if AZ) |
| `why is number 2 risky?` | `critical_finding_risk_explanation` | **Yes** (LLM planner) | **Yes (EN)** / No (AZ) | `get_finding_detail` | Yes | `llm_explanation` (EN) / `fallback` (AZ) | LLM planner call + possible LLM final answer |
| `remediation for this` | `critical_finding_remediation` | **Yes** (LLM planner) | **Yes (EN)** / No (AZ) | `get_finding_detail` | Yes | `llm_explanation` (EN) / `fallback` (AZ) | LLM planner call + possible LLM final answer |

**Key observations:**
- Simple/status/capability messages: **0 Ollama calls** ✅
- Random finding + risk: **0 Ollama calls** ✅
- Critical findings list: **1 Ollama call** (planner only, answer is deterministic) ⚠️
- Selected item tasks (details/remediation/risk): **1-2 Ollama calls** (planner + possible LLM answer) ⚠️
- General queries with evidence: **1-2 Ollama calls** (planner + LLM answer) ⚠️

---

## 7. Prompt/Reasoning Leakage Protection

### Thinking Block Stripping
- `THINKING_BLOCK_RE` (`guardrails.py:28`): strips `<think>...</think>`
- `THINKING_TAG_RE` (`guardrails.py:29`): strips `<thinking>...</thinking>`
- Applied in `clean_answer_text()` (`guardrails.py:210`)

### Internal Text Filtering
- `LEAKED_INTERNAL_TEXT_RE` (`guardrails.py:77-156`): **75+ patterns** including:
  - `We are given` ✅
  - `The user's current message` ✅
  - `The DSPM context shows` ✅
  - `The rules for this intent` ✅
  - `canonical internal` ✅
  - `Azerbaijani output quality is currently unreliable` ✅
  - `provider_planning_called`, `provider_final_called`, `final_answer_mode` ✅
  - `planner`, `tool_call`, `system_prompt`, `developer_instructions` ✅
  - Many more internal variable/function names ✅

### Detection Flow
1. `strip_thinking_blocks()` removes `<think>`/`<thinking>` blocks
2. `has_leaked_internal_text()` checks against `LEAKED_INTERNAL_TEXT_RE`
3. `is_bad_visible_answer()` combines: empty check, AZ quality, leaked text, wrong language boilerplate, broken encoding, CJK, malformed tokens
4. If bad answer detected → answer is replaced with safe fallback

### Fallback Behavior
- `_finalize_visible_answer()` (`service.py:802-813`): catches exceptions from translation, returns `cleaned` text
- If AZ translation fails → returns English cleaned text (no banner)
- If AZ translation quality fails → returns English cleaned text

### Guardrails Run Before Every Response
- `validate_output()` called for evidence-backed answers
- `_finalize_visible_answer()` called for all answers
- Both streaming and non-streaming paths use `handle_chat()` → same guardrails

---

## 8. Azerbaijani Language Behavior

### Detection
- `analyze_message()` in `language.py:560` detects language via character analysis + word patterns
- `detect_language_metadata()` (`language.py:480`) checks AZ/EN characters, command words, and patterns
- Session language preference persists across turns

### AZ Fallback Banner
**Still exists** at `translator.py:11-14`:
```python
AZ_QUALITY_FALLBACK_NOTE = (
    "Azerbaijani output quality is currently unreliable with the local model, "
    "so I am showing the answer in English to avoid incorrect wording."
)
```

**Can it reach the user?** **YES** — at `translator.py:192`:
```python
return f"{AZ_QUALITY_FALLBACK_NOTE}\n\n{canonical}"
```
This is returned when both AZ translation attempts fail quality checks. However, `LEAKED_INTERNAL_TEXT_RE` in `guardrails.py:111` **blocks** this text from reaching the user via `is_bad_visible_answer()`. So the banner is **defined but blocked by guardrails**.

### AZ Answer Flow
1. **Simple messages** (greeting, status, capability, identity): deterministic canned response → **0 Ollama calls** ✅
2. **Selected item tasks** (details, remediation, risk): deterministic `_deterministic_item_answer()` → **0 Ollama calls** ✅
3. **Random finding + risk**: deterministic `_deterministic_random_finding_risk_answer()` → **0 Ollama calls** ✅
4. **Functional tasks** (scan comparison, history, etc.): deterministic renderers → **0 Ollama calls** ✅
5. **Critical findings list**: deterministic `_render_critical_findings()` → **0 Ollama calls** ✅
6. **General queries with evidence**: LLM answer (EN) + AZ translation → **2 Ollama calls** (planner + answer + translation) ⚠️
7. **General queries without evidence**: LLM answer → **1 Ollama call** ⚠️

---

## 9. Helpful/Unhelpful UI Status

| Check | Result |
|-------|--------|
| `👍` in frontend source | **NOT FOUND** |
| `👎` in frontend source | **NOT FOUND** |
| `feedback` in frontend source | **NOT FOUND** |
| `helpful` in frontend source | **NOT FOUND** |
| `unhelpful` in frontend source | **NOT FOUND** |
| `copilot/feedback` in frontend source | **NOT FOUND** |
| `feedback` in CSS | **NOT FOUND** |
| Backend feedback endpoint | **NOT FOUND** |
| `FeedbackRequest` schema | **NOT FOUND** |
| `log_feedback` function | **NOT FOUND** |
| Tests referencing feedback | **NOT FOUND** |

**Conclusion:** Helpful/Unhelpful buttons are **completely removed** from the codebase. No source code creates them. If they appear in a user's browser, it is due to **browser cache** (hard refresh with Ctrl+F5 required).

---

## 10. Performance Bottlenecks

| # | Bottleneck | File/Function | Current Behavior | Severity | Recommended Fix |
|---|-----------|---------------|------------------|----------|-----------------|
| 1 | **LLM planner for complex DSPM messages** | `planner.py:504-517` | Calls Ollama with `PLANNER_PROMPT` for any message not matching simple/known patterns | **High** | Skip LLM planner for all concrete task types (list, detail, remediation, risk, functional) |
| 2 | **Double Ollama call (planner + answer)** | `service.py:1106-1130` | For general DSPM queries: 1 call for planning + 1 for answer | **High** | Use deterministic routing for all known DSPM tasks |
| 3 | **AZ translation can add 1-2 Ollama calls** | `translator.py:165-192` | `translate_to_azerbaijani()` calls Ollama up to 2 times if quality fails | **Medium** | Add more deterministic AZ translations, reduce LLM fallback |
| 4 | **Same token budget for all tasks** | `llm_client.py:23` | `num_predict=256` for all calls including short status checks | **Low** | Differentiate: 64 for status, 160 for short answers, 256 for long |
| 5 | **No streaming for non-stream endpoint** | `router.py:24-26` | `/chat` waits for full response | **Low** | Already has `/stream` endpoint; no change needed |
| 6 | **Session lock per conversation** | `service.py:906-907` | Acquires asyncio.Lock per conversation | **Low** | Only affects concurrent requests to same conversation |

---

## 11. Test Coverage

### Current Tests: 89 passing (1,738 lines)

| Class | Tests | Coverage |
|-------|-------|----------|
| `CopilotMvpTests` | 47 | Core flows, routing, session, tools, language, artifacts |
| `CopilotFrontendStaticTests` | 3 | Widget elements, behaviors, CSS |
| `CopilotLanguageTests` | 6 | Language detection, intent detection, mixed commands |
| `CopilotPlannerTests` | 2 | Task type routing, provider plan override |
| `CopilotGuardrailTests` | 11 | AZ translation, quality gates, canned responses, corrections |
| `CopilotNoThinkPromptTests` | 17 | `/no_think`, prompt content, payload, guardrails |

### Missing Tests

| Area | Missing Test | Priority |
|------|-------------|----------|
| No-think | Runtime system prompt starts with `/no_think` | ✅ Exists |
| think:false | Ollama payload has top-level `think:false` | ✅ Exists |
| Simple bypass | `işləyirsən` bypasses Ollama completely | ✅ Exists (`test_short_azerbaijani_smalltalk_uses_canned_response_without_llm`) |
| Random finding risk | Routes to `random_finding_risk` task type | ❌ Not tested |
| Leakage blocking | `We are given` blocks answer | ✅ Exists |
| AZ fallback banner | Banner is blocked by guardrails | ✅ Exists |
| Helpful/Unhelpful | Buttons removed from frontend | ❌ Not tested (static source test) |
| Max one provider call | Simple messages use 0 calls | ❌ Not tested for all paths |
| Deterministic rendering | List/detail/remediation use deterministic renderers | Partially tested |
| `test_copilot_service.py` | Service-level integration tests | **Does not exist** |

---

## 12. Priority Fix Plan

### Priority 1: Stop Leakage and Long Waits

1. **Skip LLM planner for all known DSPM task types** — Currently `plan_request()` calls Ollama for any message not matching `_KNOWN_SIMPLE_MESSAGES` or `_RANDOM_FINDING_RISK_RE`. The heuristic planner already handles all concrete task types correctly. The LLM planner call is unnecessary for list, detail, remediation, risk, functional, and correction tasks.

2. **Block `AZ_QUALITY_FALLBACK_NOTE` from reaching users** — The banner is defined at `translator.py:11-14` and used at `translator.py:192`. While `LEAKED_INTERNAL_TEXT_RE` blocks it, the root cause should be fixed: never return this banner to users. Instead, return the English cleaned text directly.

3. **Reduce AZ translation Ollama calls** — `translate_to_azerbaijani()` can call Ollama up to 2 times. Add more deterministic AZ translations to avoid LLM fallback.

### Priority 2: Improve Routing and Deterministic Answers

4. **Differentiate token budgets** — Short tasks (status, capability, identity) should use `num_predict=64`. Short answers should use `num_predict=160`. Only complex synthesis should use `num_predict=256`.

5. **Add deterministic AZ renderers for more task types** — Currently AZ selected item tasks use `_deterministic_item_answer()`. Extend this pattern to more task types.

6. **Remove `_finalize_visible_answer` translation for AZ when answer is already deterministic** — If the canonical answer is already in AZ (from canned responses or deterministic renderers), skip translation entirely.

### Priority 3: Cleanup/Testing

7. **Add `test_copilot_service.py`** — Service-level integration tests for the full `handle_chat()` flow.

8. **Add frontend static test for feedback removal** — Test that `app.js` and `styles.css` do not contain feedback-related code.

9. **Clean up backup folder** — `backend/copilot_backup_before_ai_understanding_fix/` contains old code with `qwen2.5:3b-instruct` references.

10. **Update docs** — Technical report still has some stale references.

---

## 13. Files Requiring Changes Later

| File | Change Needed |
|------|--------------|
| `backend/copilot/planner.py` | Skip LLM planner for all known DSPM task types (lines 494-519) |
| `backend/copilot/translator.py` | Remove `AZ_QUALITY_FALLBACK_NOTE` usage (line 192), add more deterministic AZ translations |
| `backend/copilot/llm_client.py` | Add differentiated `num_predict` for short/long tasks |
| `backend/copilot/service.py` | Skip AZ translation for already-deterministic answers |
| `tests/test_copilot_mvp.py` | Add random finding risk routing test, frontend feedback removal test |
| `tests/test_copilot_service.py` | Create new file with service-level integration tests |
| `backend/copilot_backup_before_ai_understanding_fix/` | Consider removal or archival |

---

## 14. Risks

| Risk | Mitigation |
|------|-----------|
| Removing LLM planner may break edge-case routing | Heuristic planner already handles all concrete task types; LLM planner is only needed for truly ambiguous messages |
| Removing AZ fallback banner may confuse developers | The banner was a developer-facing note, not user-facing; guardrails already block it |
| Reducing token budget may truncate valid answers | Test with real Ollama to verify 160 tokens is sufficient for short answers |
| Adding more deterministic AZ translations may introduce incorrect translations | Each new translation should be tested against quality gates |

---

## 15. Final Recommendation

**Fix first:** Skip the LLM planner for all known DSPM task types. This is the single highest-impact change because:
- It eliminates 1 Ollama call for every DSPM data query (list, detail, remediation, risk, functional)
- The heuristic planner already correctly identifies all these task types
- The LLM planner adds latency (2.5s timeout) and cost for no benefit
- It reduces the most common failure mode (planner returns `general` instead of specific task type)

**Fix second:** Remove the `AZ_QUALITY_FALLBACK_NOTE` banner entirely. Return English cleaned text when AZ translation fails. The banner is a developer note that was never meant for users, and guardrails already block it anyway.

**Fix third:** Add differentiated token budgets (`num_predict`) for short vs. long tasks. This is a simple change with measurable latency improvement for the most common (short) interactions.
