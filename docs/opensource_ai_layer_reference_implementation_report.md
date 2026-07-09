# Open-Source AI Layer Reference Implementation Report

Date: 2026-07-06
Branch: copilotv2

## External repos inspected

README/docs and architecture-level material were inspected only. No external code was copied.

- `langchain-ai/langchain`: README and retrieval docs. License observed as MIT.
- `run-llama/llama_index`: README and RAG overview docs. License observed as MIT.
- `infiniflow/ragflow`: README. License observed as Apache-2.0.
- `cube-js/cube`: README. License observed as Cube Core semantic layer, Cube Client MIT, Cube Backend Apache-2.0.
- `grossiweb/ToolRoute`: README. License observed as MIT.
- `alvinreal/awesome-opensource-ai`: README/list. Used only as a curated reference label.
- `rohitg00/pro-workflow`: README. License was not clearly verified from the reachable page, so no implementation material was copied.
- `Lumen-Labs/brainapi`: README and license. License observed as Business Source License 1.1 with restrictions before the change date, so no implementation material was copied.
- `Denis2054/Context-Engineering-for-Multi-Agent-Systems`: README. License observed as MIT.
- `jamjet-labs/jamjet`: README. License observed as Apache-2.0.
- `KimYx0207/Meta_Kim`: README. License observed as Apache-2.0.
- `mem0ai/mem0`: README and overview docs. Used only for memory architecture comparison.

Not reachable as useful README/docs during inspection:

- `arieslao/human-ai-brain-mapping`
- `clagentic/clagentic-router`

## Patterns used

- Explicit layer registry: local Copilot layers now have a developer-facing contract with purpose, input, output, provider policy, evidence policy, state read/write behavior, fallback behavior, and audit fields.
- Brainmap-to-layer metadata: `ResponseBrainmap` metadata now includes active/source/next/blocked layers and policy reasons.
- Deterministic evidence boundary: structured DSPM, task-frame, professional workflow, scan, artifact, utility, and model-status routes expose provider/verbalizer denial reasons instead of silently relying on implicit policy.
- Route confidence and importance: brainmap metadata now includes lightweight route confidence, contextual importance, clarification policy, deterministic renderer policy, and AI-arbiter escalation placeholders.
- Preference memory metadata: assistant behavior/style preference turns expose the memory/preference layer and state-write intent.

## Patterns rejected

- No LangChain, LlamaIndex, RAGFlow, mem0, ToolRoute, JamJet, Meta_Kim, BrainAPI, Cube, or workflow dependency was added.
- No external hosted router, MCP bridge, code executor, vector system, cloud API, or multi-agent framework was introduced.
- No external code was copied. Local patterns were implemented from the existing Copilot architecture.
- BrainAPI implementation code was not adapted because its reachable license is BSL 1.1 with commercial-use restrictions before the change date.
- pro-workflow implementation code was not adapted because license compatibility was not clearly verified from the reachable material.

## Local layers added and clarified

Added `backend/copilot/ai_layers.py` with these layer IDs:

- `INPUT_UNDERSTANDING`
- `SITUATION_ROUTE`
- `CONVERSATION_STATE`
- `EVIDENCE_RAG`
- `TASK_WORKFLOW`
- `RESPONSE_BRAINMAP`
- `CONTROLLED_VERBALIZER`
- `FALLBACK`
- `SAFETY_POLICY`
- `POLISH_VALIDATION`
- `MEMORY_PREFERENCE`
- `EVAL_GOLDEN_TEST`

Each layer has:

- `layer_id`
- `purpose`
- `input`
- `output`
- `provider_allowed`
- `evidence_required`
- `state_read`
- `state_write`
- `fallback_behavior`
- `audit_metadata`

## Files changed

- `backend/copilot/ai_layers.py`
- `backend/copilot/response_brainmap.py`
- `backend/copilot/service.py`
- `backend/copilot/audit.py`
- `tests/test_ai_layer_architecture_contract.py`
- `docs/opensource_ai_layer_reference_gap_analysis.md`
- `docs/opensource_ai_layer_reference_implementation_report.md`

## Tests added or updated

Added:

- `tests/test_ai_layer_architecture_contract.py`

The test verifies:

- Brainmap layer metadata is emitted.
- Selected finding context remains preserved through structured follow-up turns.
- Structured DSPM evidence routes keep provider final and controlled verbalizer replacement blocked.
- Style preference turns map to `MEMORY_PREFERENCE`.
- Short contextual input is not silently discarded.
- Model-status route exposes safe provider/verbalizer denial metadata.
- Internal fallback text is not visible.

## Commands run

Initial repository checks:

```text
git status
git branch --show-current
git log --oneline -8
```

Red test before implementation:

```text
python -m unittest tests.test_ai_layer_architecture_contract -v
```

Result: failed with `ImportError` because `backend.copilot.ai_layers` did not exist yet.

Verification after implementation:

```text
python -m unittest tests.test_ai_layer_architecture_contract -v
python -m unittest tests.test_p4ab_structured_followup_regression -v
python -m compileall backend/copilot
python -m unittest tests.test_p4b_controlled_verbalizer_runtime tests.test_p4b_verbalizer_timeout_fallback tests.test_p4b_natural_variation_policy tests.test_p4b_brainmap_validation -v
python -m unittest tests.test_p4a_response_brainmap_contract tests.test_p4a_brainmap_route_coverage tests.test_p4a_brainmap_provider_policy -v
python -m unittest tests.test_p3_fast_situation_arbiter tests.test_p3_capability_typo_no_think tests.test_p3_script_truncation_polish -v
python -m unittest tests.test_p2_conversation_polish_gate tests.test_p2_answer_invariants tests.test_p2_adversarial_phrase_matrix -v
python -m unittest tests.test_p1_task_frame_controller tests.test_p1_scoped_followup_resolution tests.test_p1_correction_answer_obligation -v
python -m unittest tests.test_p0_situation_intelligence_guardrails tests.test_p0_scope_recovery tests.test_p0_scan_action_boundary -v
python -m unittest tests.test_provider_health_circuit_breaker tests.test_model_status_route tests.test_compliment_fastpath_model_down -v
python -m unittest tests.test_zero_provider_performance_pass -v
python -m unittest tests.test_greeting_status_simple_fast_paths tests.test_zero_provider_small_talk -v
python -m unittest discover tests
```

## Full test result

All targeted suites passed.

Full discovery result:

```text
Ran 888 tests in 174.114s

OK
```

## Remaining limitations

- No full AI arbiter was implemented. The new metadata includes `should_escalate_to_ai_arbiter` so that a later arbiter can be added without changing the metadata contract.
- Route confidence is deterministic policy metadata, not a learned confidence model.
- The layer registry is a developer/runtime map; it does not rewrite retrieval, routing, or verbalization behavior.
- Two requested external repos were not reachable as useful README/docs references during inspection.
- Compact context and open-gaps notes were not updated because the implementation is already captured in these dedicated reports and tests.
