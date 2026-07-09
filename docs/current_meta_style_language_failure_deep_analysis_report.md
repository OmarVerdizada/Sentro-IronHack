# Current Meta / Style / Language Failure Deep Analysis Report

Date: 2026-07-05
Branch inspected: `copilotv2`
Scope: analysis-only. No runtime code changes.

## A. Executive Summary

The current Copilot is strong on factual DSPM routes, but weak on assistant-behavior meta, style feedback, and short clarification turns. The failing transcript is not primarily a scan-data problem. It is a route-taxonomy and fallback-boundary problem:

- Repeated greetings have variant code, but real-chat state likely does not preserve or reuse the repetition counter reliably across the exact UI/session path, and only `greeting` gets variant override.
- `ollama işləyir?` is covered by model/provider status patterns, but `hal hazırda model işləyir?` is not: `provider_health.is_model_status_question()` detects down/error wording for `model`, not neutral positive `model işləyir?`.
- Assistant-behavior complaints are split across count-conflict, wrong-route, language complaint, and generic complaint paths. There is no first-class `ASSISTANT_BEHAVIOR_META` controller.
- Style feedback like `Çox uzun uzadı cavab verirsən` is not stored as `preferred_verbosity=short` unless it is phrased as previous-answer condense (`əvvəlki cavabı qısa de`).
- Meta/style/clarification messages can still fall into `generate_general_answer()` and `_call_ollama_with_language_retry()` when no deterministic detector matches and provider health is not open.
- The final polish gate blocks known internal strings, Arabic/Persian script, truncation, and a small set of Turkish/mixed terms, but it does not detect broad malformed Azerbaijani nonsense such as `ticaartdaam`, `Söyüyünüz`, `möjü`, or provider-written apology sludge.
- The emitted standalone line `Öncəki çevirinin zəif Azərbaycan dili` was not found as an exact source string in backend/tests/docs. Most likely it came from provider output or a provider diagnostic/header that passed the final gate. This remains uncertain without the live audit metadata for that turn.
- Golden tests cover many factual, scope, and language routes, but not this whole class as a continuous transcript: repeated greeting variation in UI-like session behavior, neutral model-status wording, style feedback memory, `nə?` about prior assistant output, internal note leakage, and provider fallback blocked for all meta/style categories.

## B. Current Architecture Map

Current request flow, relevant to this failure:

```text
frontend/app.js
  sends conversation_id from sessionStorage when available
backend/copilot/router.py
  /chat -> service.handle_chat()
service.handle_chat()
  wraps _handle_chat_impl()
  then applies LanguageService.enforce_language()
  then ConversationPolish.validate_final_answer()
service._handle_chat_impl()
  load memory/history + session_context
  provider_health.is_model_status_question()
  route_dispatcher.dispatch()
  situation_classifier.classify_situation()
  conversation_repair / professional workflows / P0/P1 handlers
  route_message() contract route
  heuristic_plan() / optional plan_request()
  canned response
  deterministic selected/factual routes
  no-evidence provider fallback -> generate_general_answer()
```

Module roles:

- `RouteDispatcher`: early deterministic precedence for malformed/language complaints, previous-answer rerender/condense, wrong-route complaints, aggregate remediation, scan delta, fix-now, and professional follow-ups. It does not implement a broad assistant-behavior taxonomy.
- `SituationGuardrails`: P0 guardrails for scan-action boundary, count-scope follow-ups, scope correction, tracking complaints, wrong-route recovery, and capability typos.
- `FastSituationArbiter`: zero-provider classifier for capability typo, greeting, status, thanks, praise, and unknown short input. It blocks some short provider fallback, but does not classify multi-word style/meta feedback.
- `ConversationState v2`: stores last answer, selected/shown/count/artifact context, active task frame, and preferences. It has `preferred_verbosity`, but only existing condense paths clearly update it.
- `TaskFrameController`: preserves scoped DSPM task obligations such as "one MEDIUM alert detail"; not designed for assistant-output clarification like `nə?`.
- `ConversationPolish`: final invariant gate. Good for scope, operation boundary, known language/internal leakage, and length trimming for known routes. It is not a general Azerbaijani quality validator.
- `LanguageService`: language normalization, language complaint detection, malformed `önçük` complaint, known repairs, and final language enforcement.
- `ProviderHealth`: in-memory circuit breaker and model-status detector. It prevents provider calls when unhealthy, not when provider quality is bad.
- `Service fallback paths`: `generate_general_answer()`, `generate_answer()`, `generate_selected_item_answer()`, `_finalize_visible_answer()`, and `_call_ollama_with_language_retry()` still call local Ollama in allowed cases.

## C. Turn-by-Turn Failure Analysis

### 1. `salam`

- AI answer: `Salam, hazıram. İstəsəniz, son scan üzrə riskləri prioritetləşdirə bilərik.`
- Expected route/category: `social.greeting`, zero-provider, variant-aware.
- Actual likely route/category: contract `greeting` or social verbalizer/canned greeting.
- Why likely happened: `intent_router.route_message()` maps normalized `salam` to `greeting`. `_handle_contract_route()` later overrides greeting with `_social_greeting_variant()`.
- Evidence: `intent_router.py::route_message` lines 240-255; `service.py::_handle_contract_route` lines 3177-3190; `service.py::_social_greeting_variant` lines 2728-2748.
- Zero-provider expectation: yes.
- Severity: low for first turn.

### 2. `necəsən`

- AI answer: `Yaxşıyam, sağ ol 🙂 DSPM riskləri ilə bağlı istədiyini soruşa bilərsən.`
- Expected route/category: `social.status_check`, zero-provider, short.
- Actual likely route/category: `small_talk_status`.
- Why likely happened: exact status patterns map to `small_talk_status`; social verbalizer may add the emoji/polish.
- Evidence: `intent_router.py::route_message` lines 241-255; `_handle_contract_route` lines 3177-3187.
- Zero-provider expectation: yes.
- Severity: low.

### 3-4. repeated `salam`

- AI answer repeated exactly: `Salam, hazıram. İstəsəniz, son scan üzrə riskləri prioritetləşdirə bilərik.`
- Expected route/category: `social.greeting` with `social_repetition_count` increasing and different `response_variant_id`.
- Actual likely route/category: same greeting variant every time.
- Why likely happened:
  - Variant selection reads `session_state["social_repetition_count"] + 1`.
  - `_store_contract_list_context()` increments `social_repetition_count` for `route.intent == "greeting"`.
  - If `session_state` is missing, reset, not saved, or the UI sends a new `conversation_id`, the count returns to 1 each turn.
  - Frontend stores `copilotConversationId` in sessionStorage, but it is reset in several places; if the failing run cleared it or used stream/new chat behavior, backend state resets.
  - The tests prove variation for a stable test conversation id, not necessarily the real UI path.
- Evidence: `service.py::_social_greeting_variant` lines 2728-2748; `_store_contract_list_context` lines 3038-3039; `frontend/app.js` search hits conversation id at lines 374, 787-788, 904, 912-913, 5867.
- Zero-provider expectation: yes.
- Severity: medium. It erodes trust and exposes state/session inconsistency.

### 5. `hal hazırda model işləyir?`

- AI answer: `Bəli, işləyirəm. DSPM scan, finding, risk və remediation suallarında kömək edə bilərəm.`
- Expected route/category: `capability.model_status` / `model_status`, zero-provider, answer about provider/Ollama state.
- Actual likely route/category: assistant status / small-talk/self-status.
- Why likely happened:
  - `provider_health.is_model_status_question()` recognizes explicit `model status`, `provider status`, `ollama status`, `model down`, `model işləmir`, `model niyə cavab vermir`, and `ollama işləyir`.
  - It does not recognize neutral positive `model işləyir?` unless the word is `ollama`.
  - `situation_classifier` has `model isleyir`, but the service's deterministic provider-health route runs before dispatcher/classifier and likely misses the phrase; later generic status/capability paths answer as the assistant.
- Evidence: `provider_health.py::is_model_status_question` lines 196-209; `service.py::_handle_chat_impl` lines 4063-4079; `situation_classifier.py` model-status detection line 476.
- Zero-provider expectation: yes.
- Severity: high. Users are asking provider health, not assistant personality.

### 6. `ollama işləyir?`

- AI answer: `Model üçün son qeydə alınmış kritik xəta yoxdur. Struktur DSPM sorğuları yenə də modeldən asılı olmadan işləyir.`
- Expected route/category: `model_status`.
- Actual likely route/category: `model_status`.
- Why likely happened: `provider_health.is_model_status_question()` explicitly matches `ollama` + `isleyir`.
- Evidence: `provider_health.py` lines 206-208.
- Zero-provider expectation: yes.
- Severity: working path.

### 7. `Ozaman niyə salam dedikdə eyni cavabı verirsən? biz bu problemi həll etmişdik`

- AI answer: selected-finding/count-route meta template: `Bu, seçilmiş tapıntı sualı yox...`
- Expected route/category: `ASSISTANT_BEHAVIOR_META.repeated_answer_complaint`.
- Actual likely route/category: `why_previous_answer` or generic meta route.
- Why likely happened:
  - Existing `detect_why_previous_answer()` requires why + previous answer tokens and returns a generic selected-finding/count explanation.
  - There is no repeated-answer complaint detector that references greeting variant state.
- Evidence: `route_dispatcher.py::detect_why_previous_answer` lines 168-182; `service.py::_render_why_previous_answer` lines 813-827.
- Zero-provider expectation: yes.
- Severity: high. The response explains the wrong class of mistake.

### 8. `Nə deyirsən anlamadım`

- AI answer: `_complaint_repair_answer` selected-finding apology + `Say, siyahı və ya müqayisə...`
- Expected route/category: `clarify_previous_response` about the immediately previous assistant answer.
- Actual likely route/category: `complaint` / clarification fallback.
- Why likely happened:
  - Language-understanding can detect `previous_answer_clarification`, but service/dispatcher does not have a deterministic handler for that class.
  - Planner maps short `niyə?/now?`-style confusion to `complaint`, and `_complaint_repair_answer()` is selected-finding-specific.
- Evidence: `language_understanding.py` lines 309-310; `planner.py` lines 859-871 and 897-902; `service.py::_complaint_repair_answer` lines 170-178.
- Zero-provider expectation: yes.
- Severity: high.

### 9. `Çox uzun uzadı cavab verirsən`

- AI answer: malformed Azerbaijani apology, likely provider-generated.
- Expected route/category: `response_too_long_feedback`, update `preferred_verbosity=short`, answer very briefly.
- Actual likely route/category: no deterministic match -> no-evidence provider fallback.
- Why likely happened:
  - Condense route only matches terms such as `qisa de`, `daha qisa`, `make it shorter`, and only when there is previous answer context.
  - `preferred_verbosity` is updated in service only for `prof.CONDENSE`, not for "you are too long" feedback.
  - If no route matches, `not plan.requires_evidence` calls `generate_general_answer()` and then `_finalize_visible_answer()`, which may translate provider output.
- Evidence: `professional_workflows.py` lines 175-183; `service.py` lines 1486-1491; provider fallback lines 4841-4863; `generate_general_answer` lines 3808-3823.
- Zero-provider expectation: yes.
- Severity: P0/high because malformed provider output became visible.

### 10. AI emitted `Öncəki çevirinin zəif Azərbaycan dili`

- Important classification: this is AI output, not user input.
- Expected behavior: no internal note/header/diagnosis line should be visible.
- Actual likely route/category: provider output or provider retry artifact that passed final gates.
- Why likely happened:
  - Exact phrase searches for `Öncəki`, `çeviri`, `zəif Azərbaycan`, `translation weak`, and `weak Azerbaijani` found no exact source/template in active backend/tests/docs.
  - Related source strings exist for previous-answer translation and malformed `önçük`, but not this phrase.
  - Polish gate forbids known internal strings and some mixed terms; it does not ban `çeviri` or "weak Azerbaijani" style diagnosis headers.
- Evidence: static search result: no exact source phrase; related hits in `service.py` line 879, `situation_classifier.py` lines 340/417.
- Zero-provider expectation: deterministic routes should have prevented provider output for this turn.
- Severity: P0/high. Internal-note leakage is a visible trust failure.

### 11. User: `nə?`

- AI answer: more malformed provider-like Azerbaijani.
- Expected route/category: `clarify_previous_response`, attached to previous AI output.
- Actual likely route/category: unknown short input or general no-evidence provider fallback, depending actual classifier path.
- Why likely happened:
  - Last answer text is stored (`last_answer_text`), but no deterministic route maps bare `nə?` to "explain my previous answer" or "I emitted a bad line".
  - `TaskFrameController` short continuation is scoped to DSPM tasks, not assistant-output explanation.
  - `FastSituationArbiter` only blocks lightweight short input if it reaches the deterministic situation path; if the dispatcher/planner path classifies it as generic, provider may still be used.
- Evidence: `session_context.py` lines 315-317; `service._meta_no_provider_response` lines 1000-1005; `task_frame_controller.py` short continuation is about item/detail frames; `fast_situation_arbiter.py` lines 207-216.
- Zero-provider expectation: yes.
- Severity: P0/high.

## D. Root Cause Tree

```text
assistant behavior meta missing
  no first-class repeated-answer complaint
  no assistant-output clarification route
  no answer-quality complaint route
  existing meta answers assume selected-finding/count route mistakes

style preference missing
  preferred_verbosity exists
  only previous-answer condense updates it
  "too long" feedback does not update it
  response length policy ignores user preference

provider fallback leakage
  unmatched no-evidence turns call generate_general_answer()
  healthy provider can still produce low-quality AZ
  circuit breaker only handles crash/unhealthy provider

repeated greeting state bug / session gap
  variation depends on social_repetition_count
  real transcript shows count did not advance or conversation_id reset
  current tests do not cover UI/session reset behavior

model status variant gap
  "ollama işləyir?" matched
  neutral "model işləyir?" not matched by provider_health
  assistant status answers beat provider/model status intent

malformed Azerbaijani quality gate gap
  exact known bad strings are blocked
  broad nonsensical Latin/AZ/Turkish hybrids pass
  final gate validates language family more than semantic word quality

generic apology template overuse
  _complaint_repair_answer says selected finding/count/list/compare
  it is used for "I don't understand" and route complaints

short clarification context gap
  last_answer_text is stored
  no bare "nə?" / "nə dedin?" previous-assistant-output route

test coverage gap
  tests cover old malformed word and factual transcripts
  missing full meta/style/language transcript
```

## E. Code-Level Findings

| file/function | observed behavior | risk | transcript line | suggested fix direction |
|---|---|---|---|---|
| `backend/copilot/provider_health.py::is_model_status_question` | Matches `model status`, down/error model wording, and `ollama isleyir`, but not neutral `model isleyir`. | Model/provider status gets confused with assistant self-status. | `hal hazırda model işləyir?` | Add model/provider neutral positive variants and make model status beat assistant status. |
| `backend/copilot/service.py::_social_greeting_variant` | Uses `social_repetition_count` to choose local greeting variants. | If session count is missing/reset, same variant repeats. | repeated `salam` | Persist social repetition in typed state or robust per-conversation social state; test UI-like conversation id behavior. |
| `backend/copilot/service.py::_store_contract_list_context` | Increments `social_repetition_count` only for contract `greeting`. | Other social paths/canned/verbalizer paths may not update same counter; state path can diverge. | repeated greeting | Centralize social repetition state and update from all social routes. |
| `backend/copilot/route_dispatcher.py::detect_why_previous_answer` | Generic why-previous route does not distinguish assistant behavior complaints from selected-finding/count route mistakes. | Wrong explanation template. | `niyə salam dedikdə...` | Add `repeated_answer_complaint` before count/selected-finding explanations. |
| `backend/copilot/service.py::_render_why_previous_answer` | Hardcoded selected-finding/count-route explanation. | Inappropriate for style/greeting/meta complaints. | `Ozaman niyə...` | Split answer renderers by meta subtype. |
| `backend/copilot/service.py::_complaint_repair_answer` | Tells user to ask count/list/compare and mentions selected-finding context. | Wrong for "I don't understand" and style feedback. | `Nə deyirsən anlamadım` | Limit this template to selected-finding hijack; add previous-output clarification. |
| `backend/copilot/professional_workflows.py::detect_professional_followup` | Condense detection covers `qisa de`, `daha qisa`, etc. with previous answer context. | Feedback "you are too long" is not treated as preference. | `Çox uzun uzadı...` | Add style feedback detector independent of previous-answer command phrasing. |
| `backend/copilot/conversation_state.py::UserPreferenceState` | `preferred_verbosity` exists and serializes. | Preference state is available but underused. | style feedback and later turns | Update on style feedback; consume in response-length policy. |
| `backend/copilot/conversation_polish.py::_length_policy` | Applies route-based budgets for greeting/meta/scan operation. | Does not use `preferred_verbosity`; provider long answers can pass if not classified as meta/fallback. | long provider answer | Enforce user preference at final gate and route controller. |
| `backend/copilot/service.py::generate_general_answer` | Calls provider for no-evidence general answers. | Meta/style questions leak to provider if not deterministically classified. | bad AZ apology | Block provider for assistant-behavior meta/style categories. |
| `backend/copilot/service.py::_finalize_visible_answer` | Azerbaijani target can call `translate_to_azerbaijani` with provider. | Bad provider English plus translation can produce malformed AZ. | bad AZ apology | Do not translate provider meta/style output; use deterministic local responses. |
| `backend/copilot/conversation_polish.py::validate_final_answer` | Blocks known internal text, known Turkish/English fragments, Arabic script, truncation. | Novel malformed AZ words and internal diagnosis labels pass. | `ticaartdaam`, `möjü`, `Öncəki çevirinin...` | Expand quality gate and add "provider meta/style replacement" rule. |
| `backend/copilot/language_service.detect_malformed_output_complaint` | Detects known `önçük` and trailing `tə` complaint. | Does not detect broad "bad Azerbaijani" feedback unless exact language complaint terms match. | `əvvəlki cavabın dili zəif idi` class | Add language quality complaint subcategory using previous answer. |
| `backend/copilot/language_understanding._score_intents` | Detects `previous_answer_clarification`, but service does not route it as first-class deterministic output. | Classification signal is dropped. | `nə?`, `anlamadım` | Wire previous-answer clarification into dispatcher/service. |

## F. Route / Fallback Call Graphs

### Style feedback leakage

```text
User: Çox uzun uzadı cavab verirsən
  not matched as previous-answer condense ("qisa de" etc.)
  not matched as language complaint
  not matched as wrong-route complaint
  heuristic/general no-evidence route
  service: not plan.requires_evidence
  provider_health allows provider
  generate_general_answer()
  _call_ollama_with_language_retry()
  _finalize_visible_answer() may translate to AZ
  polish gate misses malformed lexical patterns
  bad visible Azerbaijani answer
```

### Neutral model status miss

```text
User: hal hazırda model işləyir?
  provider_health.is_model_status_question()
    "model" present
    no "status"
    no "işləmir/cavab vermir/down"
    no "ollama"
    returns False
  later social/status/capability path treats as assistant status
  answer says "I am working" instead of provider status
```

### Repeated greeting repeat

```text
User: salam
  route_message -> greeting
  _social_greeting_variant(session_state)
  reads social_repetition_count
  if missing/reset -> current = 1
  same first variant
  save path increments only if same conv/session context survives
  UI/session reset or social path divergence -> same answer repeats
```

### `nə?` after AI bad line

```text
AI emits bad/internal line
User: nə?
  last_answer_text exists
  no ASSISTANT_BEHAVIOR_META.clarify_previous_response
  TaskFrame only handles scoped DSPM detail continuations
  short input may be unclear/general
  provider fallback possible
  malformed AZ apology visible
```

## G. Missing Taxonomy Proposal

Proposed family:

```text
ASSISTANT_BEHAVIOR_META
```

| category | examples | provider allowed? | state updates | expected length | fallback behavior | metadata |
|---|---|---:|---|---|---|---|
| `repeated_answer_complaint` | `niyə salam dedikdə eyni cavabı verirsən`, `eyni cavabı təkrarlayırsan` | no | increment/reset social repetition diagnostic; mark complaint | 1-2 sentences | acknowledge and vary next social response | `assistant_meta_subtype`, `social_repetition_count`, `response_variant_id` |
| `response_too_long_feedback` | `çox uzun yazırsan`, `uzatma`, `bu qədər uzun yazma` | no | `preferred_verbosity=short` | 1 sentence | "Oldu, daha qısa cavab verəcəyəm." | `preferred_verbosity_updated=true` |
| `response_too_short_feedback` | `çox qısa oldu`, `daha ətraflı yaz` | no | `preferred_verbosity=detailed` | 1 sentence | "Oldu, lazım olanda daha izahlı yazacağam." | `preferred_verbosity_updated=true` |
| `style_preference_update` | `bulletlə yaz`, `rəsmi yaz`, `sadə dildə yaz` | no | `preferred_framing` / style flags | 1 sentence | store preference if safe | `style_preference` |
| `poor_language_quality_feedback` | `Azərbaycan dilin zəifdir`, `əvvəlki cavabın dili pis idi` | no | mark last answer quality issue | 1-2 sentences | apologize and offer deterministic re-render | `language_quality_issue=true` |
| `explain_previous_response` | `nə deyirsən`, `bu nə deməkdir`, `niyə belə dedin` | no | use `last_answer_text` | <= 60 words | explain previous answer or say it was unclear | `uses_previous_answer=true` |
| `clarify_previous_response` | `nə?`, `nə dedin?`, `başa düşmədim`, `anlamadım` | no | use `last_answer_text`; no DSPM retrieval | <= 45 words | restate prior assistant answer simply | `short_clarification=true` |
| `answer_quality_complaint` | `bu nə cavabdır?`, `cavab pisdir`, `səhv cavab verdin` | no | `last_failed_route=answer_quality` | <= 45 words | ask whether user wants corrected route or shorter restatement | `answer_quality_complaint=true` |
| `internal_note_leakage_complaint` | `bu başlıq nədir?`, `niyə internal note çıxdı?` | no | mark internal leakage | 1-2 sentences | apologize; state it should not have been shown | `internal_note_leakage=true` |
| `model_status_question` | `model işləyir?`, `ollama işləyir?`, `provider status` | no | none except audit | <= 60 words | read provider health snapshot only | `provider_health_status`, `provider_circuit_state` |

## H. Recommended Implementation Plan

### P4A Assistant Behavior Meta Controller

- Goal: Add deterministic controller for assistant behavior, repeated answer, answer quality, previous response explanation, and internal note leakage.
- Files to modify: `route_dispatcher.py`, new `assistant_behavior_meta.py`, `service.py`, `situation_policy.py`, `audit.py`.
- Tests to add: `tests/test_assistant_behavior_meta_routes.py`, golden transcript replay.
- Acceptance criteria: transcript meta/style turns never call provider; no selected-finding/count apology for greeting/style complaints.
- Risk level: medium.

### P4B Style Preference Memory + Short Answer Policy

- Goal: Store and apply verbosity/style feedback.
- Files to modify: `conversation_state.py`, `session_context.py`, `conversation_polish.py`, `service.py`, `professional_workflows.py`.
- Tests to add: `tests/test_style_preference_memory.py`.
- Acceptance criteria: `Çox uzun uzadı cavab verirsən`, `qısa cavab ver`, `uzatma` set `preferred_verbosity=short`; subsequent social/meta answers stay short.
- Risk level: medium.

### P4C Model Status Variant Expansion

- Goal: Make model/provider/Ollama status route beat assistant self-status.
- Files to modify: `provider_health.py`, `situation_classifier.py`, `route_dispatcher.py` if needed.
- Tests to add: extend `tests/test_model_status_route.py`.
- Acceptance criteria: `hal hazırda model işləyir?`, `model işləyir?`, `model hazırda işləyir?`, `ollama işləyir?`, `provider status` all return `task_type=model_status`, provider calls 0.
- Risk level: low.

### P4D Malformed Azerbaijani Quality Gate Expansion

- Goal: Block malformed provider-style Azerbaijani and internal diagnosis labels.
- Files to modify: `language_service.py`, `language_validator.py`, `conversation_polish.py`, `az_vocabulary.py`.
- Tests to add: `tests/test_malformed_azerbaijani_quality_gate.py`.
- Acceptance criteria: examples from transcript are repaired or replaced; no `ticaartdaam`, `Söyüyünüz`, `möjü`, `İndiciden`, `çəviri` diagnostic leaks.
- Risk level: medium-high because phrase rules can overblock.

### P4E Golden Meta/Style Transcript Suite

- Goal: Add end-to-end coverage for this exact transcript class.
- Files to modify: `tests/test_golden_meta_style_language_failures.py`, `tests/golden/harness.py` if needed.
- Tests to add: full transcript with provider patched as hard failure for all meta/style turns.
- Acceptance criteria: repeated greeting varies, model status variants route correctly, style feedback stored, `nə?` explains previous assistant output, bad strings forbidden.
- Risk level: low.

## I. Test Coverage Gap Matrix

| failure class | current tests | missing tests | recommended test file | golden transcript needed |
|---|---|---|---|---|
| repeated greeting variation | `test_p0_situation_intelligence_guardrails::test_repeated_greetings_vary_without_provider` | UI/session reset and exact repeated text regression | extend `tests/test_greeting_status_simple_fast_paths.py` | yes |
| model status natural variants | `tests/test_model_status_route.py` | `hal hazırda model işləyir?`, neutral `model işləyir?` | `tests/test_model_status_route.py` | yes |
| assistant behavior meta questions | count/why/wrong-route tests | repeated-answer complaint, answer-quality complaint, "what are you saying" | new `tests/test_assistant_behavior_meta_routes.py` | yes |
| style feedback preference update | condense previous tests | `çox uzun`, `uzatma`, `bu qədər uzun yazma` without previous-answer wording | new `tests/test_style_preference_memory.py` | yes |
| short clarification about previous answer | language_understanding has signal | service route for `nə?`, `nə dedin?`, `anlamadım` | new meta route tests | yes |
| malformed Azerbaijani provider output | `test_p3_script_truncation_polish`, `test_mixed_azerbaijani_repair` | transcript bad words and nonsense Latin garbage | `tests/test_malformed_azerbaijani_quality_gate.py` | yes |
| internal note/header leakage | generic internal text blocks | `Öncəki çevirinin zəif Azərbaycan dili`, `translation weak` | quality gate tests | yes |
| provider fallback blocked for meta/style | zero-provider factual/social tests | hard provider failure for every meta/style subtype | assistant meta tests | yes |

## J. Immediate P0/P1/P2 Priority Recommendations

P0:

- Block provider fallback for all assistant-behavior meta/style/clarification turns. These are safe to answer deterministically and provider output is the source of the worst visible failures.
- Replace malformed Azerbaijani visible output with deterministic safe answers for meta/style contexts. The system should not try to "polish" provider sludge in these routes.
- Store style feedback immediately (`preferred_verbosity=short`) and respond in one sentence.

P1:

- Fix repeated greeting variation across real UI/session paths, not only unit harness paths.
- Expand model status variants so provider/model status beats assistant self-status.
- Add short previous-answer clarification for `nə?`, `nə dedin?`, `anlamadım`, and `başa düşmədim`.

P2:

- Broaden final language quality checks carefully with an allowlist/blocklist hybrid and route-aware replacement.
- Add audit fields showing assistant-meta subtype, previous-answer usage, provider forbidden reason, and preference updates.

## K. Non-Goals

- Do not add one regex per phrase only; add a category/controller with examples and tests.
- Do not send meta/style questions to provider.
- Do not broaden the selected-finding complaint template; narrow it to actual selected-finding hijacks.
- Do not make all answers canned permanently; deterministic meta/style fallbacks can coexist with bounded safe verbalization.
- Do not remove deterministic DSPM factual routes.
- Do not add cloud APIs, external translation, embeddings, vector DBs, or heavy dependencies.
- Do not expose shell/Git/file/browser/MCP/code-execution tools to runtime users.

## L. Appendix

### Files inspected

Context/docs:

- `CLAUDE.md`
- `AGENTS.md`
- `00_Index/Codex-Brief.md`
- `00_Index/Active-Projects.md`
- `00_Index/DSPM-Copilot-Map.md`
- `00_Index/Learning-Roadmap.md`
- `00_Index/Open-Gaps.md`
- `_generated/dspm_copilot_brain/09_CLAUDE_COMPACT_CONTEXT.md`
- `_generated/dspm_copilot_brain/10_IMPLEMENTATION_BLUEPRINT.md`
- all requested reports under `docs/` listed in the task

Source:

- `backend/copilot/service.py`
- `backend/copilot/provider_health.py`
- `backend/copilot/llm_client.py`
- `backend/copilot/route_dispatcher.py`
- `backend/copilot/situation_guardrails.py`
- `backend/copilot/fast_situation_arbiter.py`
- `backend/copilot/conversation_state.py`
- `backend/copilot/session_context.py`
- `backend/copilot/conversation_repair.py`
- `backend/copilot/conversation_polish.py`
- `backend/copilot/task_frame_controller.py`
- `backend/copilot/language_service.py`
- `backend/copilot/language_validator.py`
- `backend/copilot/az_vocabulary.py`
- `backend/copilot/az_canned.py`
- `backend/copilot/intent_router.py`
- `backend/copilot/planner.py`
- `backend/copilot/language_understanding.py`
- `backend/copilot/situation_classifier.py`
- `backend/copilot/professional_workflows.py`
- `frontend/app.js` for conversation id handling

Tests:

- `tests/test_golden_real_conversations.py`
- `tests/test_golden_transcript_harness.py`
- `tests/test_p0_situation_intelligence_guardrails.py`
- `tests/test_p0_scope_recovery.py`
- `tests/test_p0_scan_action_boundary.py`
- `tests/test_p1_task_frame_controller.py`
- `tests/test_p1_scoped_followup_resolution.py`
- `tests/test_p1_correction_answer_obligation.py`
- `tests/test_p2_conversation_polish_gate.py`
- `tests/test_p2_answer_invariants.py`
- `tests/test_p2_adversarial_phrase_matrix.py`
- `tests/test_p3_fast_situation_arbiter.py`
- `tests/test_p3_capability_typo_no_think.py`
- `tests/test_p3_script_truncation_polish.py`
- `tests/test_provider_health_circuit_breaker.py`
- `tests/test_model_status_route.py`
- `tests/test_zero_provider_small_talk.py`
- `tests/test_greeting_status_simple_fast_paths.py`

### Searches run

- Route/provider/style/language search across `backend/copilot`, `tests`, `docs`.
- Exact leakage search for:
  - `Öncəki`
  - `çeviri`
  - `zəif Azərbaycan`
  - `tərcümə`
  - `translation weak`
  - `weak Azerbaijani`
- Conversation id search in `frontend/app.js` and backend router.
- Test coverage search for `salam`, model status, `qısa`, `uzun`, `nə?`, malformed, provider, and internal note terms.

### Commands run

```powershell
git status
git branch --show-current
git log --oneline -10
rg ...
Get-Content ...
```

No unit tests were run for this analysis report. The report cites prior test results from existing reports but does not claim fresh pass/fail status.

### Uncertain findings

- Exact origin of `Öncəki çevirinin zəif Azərbaycan dili` is uncertain. Static search did not find it in active source/tests/docs, so provider output is the leading hypothesis. Live audit metadata for that turn would confirm `provider_final_called`, `translator_called`, `route_id`, and `answer_type`.
- Repeated greeting root cause is likely session/state path related because code contains variant logic and tests claim it passes under a stable conversation id. The real transcript suggests either conversation id reset, session context not persisting `social_repetition_count`, or route path divergence.
- The transcript answers contain clean Azerbaijani characters while this repository has many mojibake strings in source due Windows encoding display. The functional source logic is still identifiable, but exact visible text may differ depending runtime encoding.
