# Open-Source AI Layer Reference Gap Analysis

Date: 2026-07-06
Branch: `copilotv2`
Scope: architecture reference only. No external code copied. No dependencies added.

## 1. External Repos Reachability

Reachable at README/docs level:

- LangChain: `https://github.com/langchain-ai/langchain`, `https://docs.langchain.com/oss/python/langchain/retrieval`
- LlamaIndex: `https://github.com/run-llama/llama_index`, `https://developers.llamaindex.ai/python/framework/understanding/rag/`
- RAGFlow: `https://github.com/infiniflow/ragflow`
- Cube: `https://github.com/cube-js/cube`
- ToolRoute: `https://github.com/grossiweb/ToolRoute`
- awesome-opensource-ai: `https://github.com/alvinreal/awesome-opensource-ai`
- pro-workflow: `https://github.com/rohitg00/pro-workflow`
- BrainAPI: `https://github.com/Lumen-Labs/brainapi`
- Context Engineering for Multi-Agent Systems: `https://github.com/Denis2054/Context-Engineering-for-Multi-Agent-Systems`
- JamJet: `https://github.com/jamjet-labs/jamjet`
- Meta_Kim: `https://github.com/KimYx0207/Meta_Kim`
- mem0: `https://github.com/mem0ai/mem0`, `https://docs.mem0.ai/platform/overview`

Not reachable as usable README/docs during this pass:

- `https://github.com/arieslao/human-ai-brain-mapping`
- `https://github.com/clagentic/clagentic-router`

## 2. Files / Docs Inspected

- LangChain repository README and retrieval docs.
- LlamaIndex repository README and RAG introduction docs.
- RAGFlow repository README, key features, architecture heading, and license box.
- Cube repository README/license summary.
- ToolRoute repository README and architecture pointer.
- awesome-opensource-ai repository README/list surface.
- pro-workflow repository README.
- BrainAPI repository README architecture section and LICENSE.
- Context Engineering for Multi-Agent Systems repository README/license surface.
- JamJet repository README, policy/audit/architecture sections.
- Meta_Kim repository README and license/dependency section.
- mem0 repository README and docs overview.

## 3. Useful Patterns Found Per Layer

- Evidence/RAG: LangChain separates retrieval, chunking, retrievers, and generation; it distinguishes predictable 2-step RAG from flexible agentic/hybrid RAG. RAGFlow emphasizes explainable chunking, traceable citations, multi-recall plus reranking, and grounded answers. LlamaIndex keeps indexing/loading/querying/evaluation as separate concerns.
- Input understanding: Cube's semantic-layer framing maps vague user intent into validated measures/dimensions before execution. The useful local analogue is a structured interpretation object before scan queries run.
- Situation/route: ToolRoute exposes a route result with approach, confidence, alternatives, and fallback. The useful pattern is metadata-rich route decisions, not the external model/tool router.
- Conversation state/memory: mem0 and pro-workflow both emphasize scoped durable memory; pro-workflow also separates correction memory from knowledge memory. The local analogue is safe preference/session writes only, not raw transcript storage.
- Workflow/task: pro-workflow and Meta_Kim separate clarify, route, execute, review, verify, and writeback. The useful pattern is explicit workflow stage metadata.
- Brainmap/intermediate representation: BrainAPI uses modular adapters and typed processing stages; the useful pattern is a safe intermediate layer map before verbalization. Its BSL license means no code should be copied.
- Controlled verbalizer/context: Context Engineering emphasizes transparent context packets. The local analogue is preserving the P4B rule that the verbalizer receives safe brainmap/draft data and never decides facts.
- Fallback: ToolRoute and JamJet both make fallback explicit in route/policy output. The local gap is safe `fallback_reason` metadata on provider/verbalizer denial and timeout paths.
- Safety/policy: JamJet's strongest lesson is that runtime policy and audit are the control boundary, not prompts. Locally, provider/verbalizer denial reasons should be first-class metadata.
- Polish/validation: Meta_Kim emphasizes evidence gates and verification artifacts. Locally, the polish gate should remain a final deterministic validator, with metadata showing why it was used.

## 4. What Should Not Be Copied Or Added

- Do not add LangChain, LlamaIndex, RAGFlow, Cube, ToolRoute, mem0, JamJet, Meta_Kim, BrainAPI, or pro-workflow dependencies.
- Do not copy implementation code from any external repository.
- Do not adopt external cloud APIs, MCP routers, hosted control planes, vector stores, Redis/Celery, Docker services, code executors, or arbitrary runtime tools.
- Do not copy BrainAPI code because its current license is Lumen Platforms Business Source License 1.1 with commercial restrictions before the change date.
- Do not broaden provider-final usage or let an AI router/verbalizer replace deterministic DSPM evidence renderers.
- Do not store raw secrets, raw evidence chunks, or raw file contents as memory.

## 5. Gap Matrix

| External pattern | Local Copilot layer | Current state | Targeted gap |
|---|---|---|---|
| RAG pipeline with evidence-required routes | `EVIDENCE_RAG`, canonical answers, scan tools | Strong deterministic evidence routes exist | Make evidence layer explicit in developer/runtime metadata |
| Query interpretation into validated semantic objects | `INPUT_UNDERSTANDING`, planner, intent/router | Split across language understanding, router, planner | Add layer registry and route policy metadata |
| Route confidence, fallback, alternatives | `SITUATION_ROUTE`, dispatcher, brainmap | Confidence exists in several objects | Add unified `route_confidence`, `importance`, clarify/escalate/deterministic flags |
| Stateful task/workflow progress | `TASK_WORKFLOW`, task frame, professional workflows | P1/P4AB state works | Attach active/source/next/blocked layer metadata |
| Safe intermediate response plan | `RESPONSE_BRAINMAP` | P4A brainmap exists | Add layer alignment fields derived from family/subtype |
| Controlled context packet for verbalization | `CONTROLLED_VERBALIZER` | P4B bounded verbalizer exists | Emit safe verbalizer denial reason for structured routes |
| Runtime policy/audit deny reasons | `SAFETY_POLICY`, audit | Provider/verbalizer flags exist | Add `provider_denied_reason`, `verbalizer_denied_reason`, `policy_source_layer` |
| Preference memory | `MEMORY_PREFERENCE`, conversation state | `preferred_verbosity` exists | Make style turns visibly map to memory/preference layer metadata |
| Validation/eval gates | `POLISH_VALIDATION`, tests | P2 polish and many suites exist | Add golden architecture metadata tests |

## 6. Top 5 Targeted Improvements To Implement Now

1. Add a local AI layer registry (`backend/copilot/ai_layers.py`) describing each Copilot layer, input/output, state use, provider policy, fallback behavior, and audit metadata.
2. Extend ResponseBrainmap metadata with `active_layer`, `source_layers`, `next_layer`, `blocked_layers`, and `policy_reason`, derived locally from brainmap family/subtype.
3. Add route-policy metadata: `route_confidence`, `importance`, `should_escalate_to_ai_arbiter`, `should_clarify`, and `should_use_deterministic_renderer`. Short contextual inputs must be important when prior state exists.
4. Add safe denial reasons: `provider_denied_reason`, `verbalizer_denied_reason`, `fallback_reason`, and `policy_source_layer` for provider/verbalizer/fallback decisions.
5. Add `tests/test_ai_layer_architecture_contract.py` to assert layer metadata for selected-finding remediation, style preference memory, model status, short contextual follow-ups, and protected evidence routes without exact wording locks.
