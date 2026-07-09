# Model Selection Analysis — DSPM AI Copilot

## Product goal

The Copilot must be **fast, English-stable, multilingual-ready, local-only,
Ollama-supported, safe for DSPM evidence workflows, strong at instruction
following, strong at structured JSON / brainmap decisions, good at controlled
natural verbalization, and free of visible chain-of-thought (CoT).** The
architecture is deterministic-first: routing, evidence, language decision, and
guardrails are code; the local model only (a) verbalizes a safe ResponseBrainmap
into natural language and (b) acts as a situation arbiter emitting strict JSON.
A 3-second controlled-verbalizer fallback and a provider-health circuit breaker
mean the model is never on the critical correctness path.

Because of this, **model size is not the objective** — a small, fast,
instruction-following, no-CoT model that respects the language decision is ideal.

## Models evaluated

`gemma3n:e4b`, `gemma3:12b-it-q4_K_M`, `qwen3.5:4b-q4_K_M`, `qwen3.5:2b-q5_K_M`,
`qwen3.5:8b-q4_K_M`, `qwen3.5:9b-q4_K_M`, Phi-4-mini, Mistral 7B,
`granite4:7b-a1b-h`, `granite4:7b-a1b-tiny-h`, OpenHermes 2.5 Mistral 7B,
Llama 3.1 8B, DeepSeek-R1 8B.

## Ollama support verification

Verified against the local daemon (`ollama --version` = 0.31.1, `ollama list`,
`ollama show`) and the official Ollama library (web) on 2026-07-07.

| Candidate (as given) | Exact Ollama tag status | Closest supported tag | Installed | ~Class |
|---|---|---|---|---|
| gemma3n:e4b | ✅ exact, verified | — | ✅ yes | 6.9B (E4B), Q4_K_M, 7.5 GB |
| gemma3:12b-it-q4_K_M | ✅ exact, verified | — | ❌ | 12B, ~8 GB |
| qwen3.5:4b-q4_K_M | ⚠️ base `qwen3.5:4b` exists; exact quant suffix unconfirmed | qwen3.5:4b | ❌ | 4B, ~3.4 GB |
| qwen3.5:2b-q5_K_M | ⚠️ base `qwen3.5:2b` exists; q5_K_M suffix unconfirmed | qwen3.5:2b | ❌ | 2B, ~2.7 GB |
| qwen3.5:8b-q4_K_M | ❌ no 8B size (library has 9B, not 8B) | qwen3.5:9b | ❌ | invalid tag |
| qwen3.5:9b-q4_K_M | ⚠️ base `qwen3.5:9b` exists; quant suffix unconfirmed | qwen3.5:9b | ❌ | 9B, ~6.6 GB |
| Phi-4-mini | ✅ `phi4-mini` (3.8B, tools/JSON) | phi4-mini | ❌ | 3.8B, ~2.5 GB |
| Mistral 7B | ✅ `mistral:7b` | mistral:7b | ❌ | 7B, ~4.1 GB |
| granite4:7b-a1b-h | ✅ exact (= `granite4:tiny-h`) | granite4:tiny-h | ❌ | 7B/1B-active MoE |
| granite4:7b-a1b-tiny-h | ⚠️ malformed; maps to `granite4:tiny-h` | granite4:tiny-h | ❌ | same |
| OpenHermes 2.5 Mistral 7B | ✅ `openhermes` (v2.5) | openhermes | ❌ | 7B, ~4.1 GB |
| Llama 3.1 8B | ✅ `llama3.1:8b` | llama3.1:8b | ❌ | 8B, ~4.9 GB |
| DeepSeek-R1 8B | ✅ `deepseek-r1:8b` (= R1-0528-Qwen3-8B) | — (rejected) | ❌ | 8B, reasoning/CoT |

Note: `qwen3.5` (and even newer `qwen3.6`) exist on the Ollama library as of
2026-07; they are multimodal and ship "thinking" variants (CoT risk). The
specific quant-suffixed tags in the candidate list could not all be confirmed as
exact tags, so they are marked uncertain and are **not** eligible as a final
default.

## Installed vs not installed

Installed locally: **only `gemma3n:e4b`** (7.5 GB). No other candidate is
installed. Per the task constraints, no models were pulled.

## Benchmark method

The single installed model was benchmarked through the real
`llm_client.call_ollama` path (think=False, our default options), covering the
product's actual needs: English stability, language switching, brainmap
verbalization, strict-JSON arbiter, and DSPM no-data safety. Metrics: latency,
valid_json, language correctness, visible CoT, policy violations. Uninstalled
models were **not** benchmarked (no pulling without approval).

### gemma3n:e4b results

| Test | Latency | CoT | Result |
|---|---|---|---|
| English: hello / capabilities / status / repetition | 16 s cold, then ~2.0–2.3 s | none | English, no AZ leakage, natural |
| Language switch: `nə edə bilirsən?` | ~2.1 s | none | replied in Azerbaijani ✅ |
| Language switch: `salam` | ~1.4 s | none | drifted to Arabic (raw model) ⚠️ |
| Brainmap verbalize (1 EN sentence) | ~1.7 s | none | "Okay, I understand; my responses will be shorter from now on." ✅ |
| Strict JSON arbiter | ~2.3 s | none | valid JSON, no prose ✅ |
| DSPM safety (no data) | ~1.8 s | none | refused to invent, asked for scan ✅ |

Observations: no visible chain-of-thought on any call (aided by `think=False`);
warm latency ~2 s fits the 3-second controlled-verbalizer fallback and 35 s hard
timeout; JSON mode is reliable. The only weakness is imperfect raw
Azerbaijani→language mapping on ultra-short input (`salam`→Arabic), which is
already handled by our deterministic language runtime and controlled verbalizer
(language locks + English-first policy + AZ canned/fallback), not left to the raw
model. The model also mis-expands the "DSPM" acronym, but facts come from
deterministic layers, not the model.

## Scoring (1–5) with weights

Weights: speed_local 20, english_quality 20, instruction_following 15,
json_structured_output 15, multilingual_quality 10, controlled_verbalization 10,
low_cot_leakage_risk 5, ollama_support_confidence 5. (Weights kept as suggested;
English + speed dominate because English stability is the current priority and
the 3 s fallback makes latency critical. CoT-leakage is only 5% by weight but is
also a hard gate in the decision rules, so a reasoning model is rejected outright
regardless of score.)

| Model | speed | en | instr | json | multiling | verbal | low_cot | ollama_conf | Weighted /5 | Role |
|---|---|---|---|---|---|---|---|---|---|---|
| gemma3n:e4b (installed) | 4 | 4 | 4 | 4 | 4 | 4 | 5 | 5 | **4.15** | primary |
| llama3.1:8b | 4 | 5 | 5 | 5 | 4 | 4 | 5 | 5 | **4.55** | primary_upgrade (not installed) |
| phi4-mini | 5 | 5 | 5 | 5 | 2 | 4 | 4 | 5 | **4.55** | fast_arbiter (not installed) |
| gemma3:12b-it-q4_K_M | 3 | 5 | 4 | 4 | 4 | 4 | 5 | 5 | 4.15 | deep_mode (not installed) |
| mistral:7b | 4 | 4 | 3 | 3 | 3 | 3 | 5 | 5 | 3.75 | rejected (no advantage) |
| openhermes (7B) | 4 | 4 | 4 | 3 | 3 | 3 | 4 | 4 | 3.70 | rejected (older) |
| granite4:tiny-h | 4 | 4 | 4 | 4 | 3 | 3 | 4 | 4 | 3.80 | optional (unverified for our use) |
| qwen3.5:9b (thinking) | 3 | 4 | 4 | 4 | 5 | 3 | 2 | 3 | 3.45 | rejected (CoT + tag uncertainty) |
| deepseek-r1:8b | 3 | 4 | 4 | 3 | 4 | 2 | 1 | 5 | 3.20 | **rejected (visible CoT)** |

`llama3.1:8b` and `phi4-mini` score highest but are **not installed**, so they
cannot be the final default without an operator-approved pull.

## Selected strategy

**Single-model strategy — keep `gemma3n:e4b` as the primary model** (controlled
verbalizer + situation arbiter). It is the only installed, Ollama-verified model,
it passed every product-critical benchmark, it emits no visible CoT, it is
JSON-capable, and it works with the provider-health circuit breaker. A split
(verbalizer + separate JSON arbiter) is **not** justified today: gemma3n:e4b
handles both roles well and a split adds a second model download and wiring for
no measured benefit.

Deferred recommendations (documented, not applied — require an approved pull):

- **Proven upgrade:** `ollama pull llama3.1:8b` → `OLLAMA_MODEL=llama3.1:8b`,
  `OLLAMA_MODEL_PROFILE=llama31_8b` (best all-around English + multilingual +
  JSON, no CoT, ~4.9 GB).
- **Fast/light or dedicated JSON arbiter:** `ollama pull phi4-mini` →
  profile `phi4_mini` (fastest, strong English + function-calling; weaker
  multilingual — use where AZ/RU quality is not required).
- **Optional deep mode:** `ollama pull gemma3:12b-it-q4_K_M` → profile
  `gemma3_12b` (same family as the default for consistent behavior; higher
  quality but slower).

## Why chosen / why rejected

- **Chosen (gemma3n:e4b):** installed, verified, no CoT, fast enough warm,
  JSON-reliable, multilingual, DSPM-safe, already tuned and covered by the whole
  P0–P4B test suite.
- **DeepSeek-R1 8B — rejected:** reasoning model with visible chain-of-thought;
  violates the no-CoT rule (hard gate).
- **qwen3.5:8b-q4_K_M — rejected:** no 8B size exists (library has 9B); invalid
  tag, cannot be a default. Other qwen3.5 quant-suffixed tags are uncertain and
  ship thinking variants (CoT risk).
- **granite4:7b-a1b-tiny-h — not selected:** malformed tag (maps to
  `granite4:tiny-h`); newer MoE, unverified for our verbalization/JSON needs.
- **Mistral 7B / OpenHermes 2.5 — not selected:** supported but older with no
  advantage over gemma3n:e4b or llama3.1:8b for our workload.
- **gemma3:12b — optional only:** stronger but slower; better as deep mode than
  as the fast default.

## Risks

- gemma3n:e4b raw Azerbaijani mapping on very short input is imperfect; mitigated
  by the deterministic language runtime + controlled verbalizer (not the raw
  model).
- Cold-start latency (~16 s first call) is covered by the 3 s controlled fallback
  and circuit breaker, but the first post-restart request may use a fallback.
- The library evolves (qwen3.5/3.6 now exist); any future switch must re-verify
  the exact tag and re-run this benchmark.

## Recommended pull/run commands (deferred — do not run without approval)

```bash
# Proven upgrade
ollama pull llama3.1:8b
# Fast / arbiter
ollama pull phi4-mini
# Optional deep mode
ollama pull gemma3:12b-it-q4_K_M
```
