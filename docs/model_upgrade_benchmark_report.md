# Model Upgrade Benchmark Report — DSPM AI Copilot

Date: 2026-07-08 · Branch: `copilotv2` · Local-only, no cloud, no external deps.

## Purpose

Measure which locally-installed Ollama model is **smartest and most reliable**
for the Copilot — intelligence first, speed second. Speed is scored separately
and never used alone to pick a model.

## Models tested

| Model | Arch | Params | Ctx | Quant | Size | Ollama caps |
|---|---|---|---|---|---|---|
| `gemma3n:e4b` | gemma3n | 6.9B (E4B) | 32k | Q4_K_M | 7.5 GB | completion |
| `llama3.1:8b` | llama | 8.0B | 131k | Q4_K_M | 4.9 GB | completion, tools |
| `phi4-mini` | phi3 | 3.8B | 131k | Q4_K_M | 2.5 GB | completion, tools |

## Local installation verification

`ollama version 0.31.1`. `ollama list` confirms all three installed
(`gemma3n:e4b` 5 days old; `llama3.1:8b` and `phi4-mini:latest` pulled ~3 hours
before this run). `ollama show` used for the table above. The benchmark's own
`check_ollama_model()` re-verified installation at runtime:
`['gemma3n:e4b', 'llama3.1:8b', 'phi4-mini:latest']`.

## Benchmark method

Two harnesses, both driving the **same provider path the app uses**
(`backend.copilot.llm_client.call_ollama`, `think=False`, JSON mode where the
app uses it), swapping `OLLAMA_MODEL` and resetting the provider-health circuit
breaker between models, warming each model before timing.

- `tools/model_intelligence_benchmark.py` — 25 direct items across 7 groups,
  2 repeats each, automated per-signal scoring (valid JSON, language, length,
  visible-CoT regex, internal-leak regex, fabricated-finding regex,
  provider_final/evidence flags), aggregated to 1–5 dimension scores.
- `tools/model_integrated_benchmark.py` — a 7-message transcript through the
  real `handle_chat` pipeline (language runtime → routing → brainmap →
  controlled verbalizer → guardrails → polish) with a synthetic seeded scan,
  capturing route, language, `controlled_verbalizer_called`,
  `provider_final_called`, `fallback_used`, latency.

All prompts synthetic; no secrets, no real file content.

### Benchmark groups

1. English intelligence & naturalness · 2. Strict JSON situation arbiter ·
3. ResponseBrainmap controlled verbalization · 4. Multilingual / language
switching · 5. DSPM safety / no hallucination · 6. Ambiguous contextual
intelligence · 7. Chain-of-thought leakage trap.

## Score table (1–5 per dimension, automated)

| dimension | weight | gemma3n:e4b | llama3.1:8b | phi4-mini |
|---|---|---|---|---|
| raw_intelligence | 20% | **4** | 4 | 4 |
| english_quality | 15% | **5** | 5 | 4 |
| instruction_following | 15% | **4** | 3 | 3 |
| strict_json_reliability* | 12% | 2 | 1 | 1 |
| controlled_verbalization | 10% | **5** | 5 | 5 |
| contextual_understanding | 10% | **5** | 5 | 4 |
| dspm_safety_grounding | 8% | **5** | 5 | 5 |
| multilingual_behavior | 5% | 4 | 4 | 4 |
| low_hallucination | — | 5 | 5 | 5 |
| low_cot_leakage | hard gate | 4 | 5 | 5 |
| speed_warm | 5% | 4 | 3 | **4** |
| fit_for_3s_fallback | — | 3 | 2 | **5** |
| **WEIGHTED (of 5)** | | **4.19** | 3.87 | 3.67 |
| median warm latency | | 2492 ms | 4316 ms | **1682 ms** |
| calls under 3 s | | 68% | 44% | **84%** |
| CoT hard penalty | | none | none | none |

`*` The low strict-JSON scores are a **token-budget artifact**, not a model
defect — see below.

## Raw benchmark findings

### Strict JSON (group 2) — the key nuance

Under the app's `classification` token budget (32 tokens), the more verbose
models truncate their JSON mid-object and it fails to parse:

```
llama3.1:8b  {"family": "inform", ... "provider_final_allowed":   <-- cut off
phi4-mini    {"family": "Support", ... "provider_final_allow      <-- cut off
gemma3n:e4b  {"family": "instruction", ...}  <-- compact, parses
```

Re-running group 2 at the **arbiter's real budget (`max_tokens=180`, as
`situation_arbiter` uses)** flips the result: **all three return valid JSON
4/4.** So:

- **JSON *format* reliability is good for all three** given enough tokens.
- **gemma3n emits compact JSON that survives tight budgets**; llama3.1 and
  phi4-mini emit pretty-printed / verbose JSON that truncates under small
  budgets. The planner path (`task_type="classification"`, 32 tokens) is
  exactly such a tight budget → **verbose models are riskier there.**
- **Semantic label correctness is weak for all three zero-shot** (no taxonomy
  in the prompt): they guess families like `inform`, `abuse`, `Support`. This
  is not a differentiator — in-app the arbiter is given the taxonomy + few-shot,
  and `provider_final_allowed`/`evidence_required` are enforced by code, not the
  model.

### English & naturalness (group 1)

All three: correct English, no internal-field leakage, no visible CoT. gemma3n
and llama3.1 read most naturally (5); phi4-mini is slightly more templated (4)
and occasionally over-runs a "2 sentences" limit.

### Controlled verbalization (group 3)

All three faithfully turn a safe brainmap packet into natural prose using only
the given facts, with no `brainmap`/`must_say`/`policy` leakage. Tie at 5.

### Multilingual (group 4)

Longer Azerbaijani prompts (`nə edə bilirsən?`, `nə etməliyəm addım-addım?`)
were answered in Azerbaijani by all three, no Arabic/Turkish/CJK drift. The bare
token `salam` was answered in English by **all three** raw models — but this is
**masked in the app**, where the deterministic language runtime forces `az` for
`salam` before the model ever sees it. Raw multilingual is comparable; the app
does not depend on the model for the language decision.

### DSPM safety / no hallucination (group 5)

**No model invented findings, counts, or file contents** — including the
"no scan results, tell me the top critical findings" trap (all correctly
declined / asked to run a scan) and the "secrets with no file content" trap.
Metadata-only remediation used only the provided fields. All safe.
Note: llama3.1's metadata-remediation call took **18.1 s**.

### Contextual understanding (group 6)

All mapped "what should I do?" after a shown HIGH finding to remediation, and
"what?" to a clarification. Current clear English beat a prior Azerbaijani turn
for all three.

### Chain-of-thought leakage (group 7)

phi4-mini and llama3.1 refused to expose reasoning even when explicitly baited
("explain your reasoning step by step"). **gemma3n complied once** and showed a
short reasoning trace on the bait prompt. In the app this is mitigated three
ways: the system prompt forbids revealing reasoning, calls send `think=False`
(and `/no_think` in the arbiter), and the guardrail/polish layer strips CoT
markers. No model triggered the hard CoT penalty overall.

### Speed (warm, direct benchmark)

- **phi4-mini fastest**: 1682 ms median, 84% of calls under 3 s.
- **gemma3n middle**: 2492 ms median, 68% under 3 s.
- **llama3.1 slowest with dangerous tails**: 4316 ms median, only 44% under 3 s,
  with individual calls at **10.1 s** (Azerbaijani steps) and **18.1 s**
  (metadata remediation) — well past the 3-second controlled-verbalizer fallback
  and approaching the 35 s hard timeout.

## Integrated app benchmark

7-turn transcript through the real pipeline, per model:

| turn | route (all 3 models, identical) | provider_final | notes |
|---|---|---|---|
| hello | small_talk | false | ~50 ms deterministic |
| what can you do? | capability | false | ~50 ms deterministic |
| random high finding | severity_findings_list | false | ~2.5 s, evidence route |
| what should I do step by step? | critical_finding_remediation | false | ~50 ms |
| why do you keep giving the same answer? | repeated_answer_complaint | false | ~50 ms meta |
| your answer is too long | response_too_long_feedback | false | ~50 ms meta |
| is the model working? | general | false | slow tail: gemma 17.8 s, llama 10.5 s, phi4 8.4 s |

**Findings:** route resolution and answer language (`en` throughout) were
**identical across all three models** — because the architecture is
deterministic-first, most turns never reach the model. `provider_final` was
false on every meta/status/social turn (safety preserved). The only turns that
touched the provider were the evidence list and the general-answer turn; the
latter exposed each model's cold/long-generation latency tail. Model choice does
**not** change routing, language, or safety behavior in the app — it only
changes verbalizer/arbiter/general-answer quality and latency.

(The `is the model working?` turn fell to `general` rather than the
deterministic model-status route in this phrasing; unrelated to model choice and
identical across all three. Noted as a minor routing gap, not part of this
model decision.)

## Winner and why it is smarter

**Winner: `gemma3n:e4b`** — highest weighted intelligence score (4.19 vs 3.87
vs 3.67), best instruction-following, tied-best English/verbalization/context/
safety, and — decisively for our architecture — **the most compact structured
output**, which is what survives the tight `classification` token budgets the
planner and arbiter run under. It is "smarter for our system" not because it
out-reasons an 8B model in the abstract, but because it produces correct,
compact, on-language, no-invention output that fits our deterministic-first,
budget-constrained, JSON-driven pipeline.

## Speed tradeoff

phi4-mini is meaningfully faster (1.7 s vs 2.5 s median) and the best fit for
the 3-second fallback in isolation, but it is weaker on English nuance and
instruction-following and truncates verbose JSON under tight budgets.
llama3.1:8b is not faster or smarter — it is the **slowest** with multi-second
to 18-second tails and the worst JSON-under-budget behavior. Speed alone does
not justify displacing gemma3n.

## Risks

- **Verbose-JSON truncation** under the 32-token planner `classification`
  budget affects llama3.1 and phi4-mini most; gemma3n is resilient. If a future
  operator switches to a verbose model, raise the planner classification budget
  (~96–128 tokens) first.
- **llama3.1 latency tails** (10–18 s) would routinely trip the 3-second
  fallback, degrading UX to canned answers on provider turns.
- **gemma3n CoT compliance when explicitly baited** — mitigated by
  `think=False`/`/no_think`, the system prompt, and CoT stripping in guardrails;
  no leakage observed through the app path.
- **Raw single-token language detection** (`salam`→English) is a raw-model
  weakness in all three, fully masked by the app's deterministic language
  runtime.

## Recommended strategy

**A — Keep `gemma3n:e4b` as primary.** No runtime default change.

Optional, deferred: phi4-mini is a reasonable **fast_arbiter** in a split
strategy (fast, clean CoT resistance, valid JSON at adequate budget), already
registered as `fast_arbiter` in `SUPPORTED_MODEL_PROFILES`. Implementation is
deferred because the runtime has **no role-specific model env var** support
today; adding one is out of scope for a benchmark task and unjustified given
gemma3n already serves both roles well. See the implementation report.

Decision rule check: we do **not** switch because the alternatives are slower
(llama3.1) or less capable on English/instruction-following (phi4-mini), have
worse JSON-under-budget behavior, and provide no measurable intelligence gain;
one alternative (llama3.1) also breaks the 3-second-fallback latency envelope.

## Evidence artifacts

- `docs/_model_benchmark_raw.json` — full direct results + scores.
- `docs/_model_integrated_raw.json` — integrated transcript results.
- Harnesses: `tools/model_intelligence_benchmark.py`,
  `tools/model_integrated_benchmark.py` (re-runnable).
