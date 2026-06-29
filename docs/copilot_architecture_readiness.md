# Copilot Architecture Readiness

| Area | Status | Notes | Next action |
| --- | --- | --- | --- |
| QA planner | implemented | Heuristic planner handles critical findings, selected-item tasks, comparison, report/export, language switching, and deterministic teaching. Some complex phrasing can still need more fixtures. | Keep expanding regression tests from real user prompts. |
| Evidence retrieval | implemented | DSPM tools retrieve findings, recent alerts, scan comparison, severity distribution, compliance mapping, history, and remediation status. | Continue keeping tools structured and language-neutral. |
| Export/PDF | partial | Artifact generation exists for session/report context. Visual PDF QA is not automated in this task. | Add visual PDF verification tests later. |
| Multilingual | partial | Azerbaijani routing, canned responses, translation cleanup, and deterministic renderers exist. Local model quality still requires guardrails. | Add more Azerbaijani fixtures and reduce translation reliance. |
| SSE streaming | partial | `/api/v1/copilot/stream` returns proper SSE event names and staged status events, then final token/done events. It still buffers `handle_chat()` internally. | Wire true provider-token streaming for LLM-only answers later. |
| Session isolation | implemented | Locks are scoped by tenant, user, and conversation ID; session context is tenant/user isolated. | Add load/lock cleanup metrics if needed. |
| RAG/pgvector | deferred | Not implemented by design; plan exists in `docs/copilot_phase3_rag_plan.md`. | Implement only after deterministic workflows stabilize. |
| Helpful/Not helpful feedback | removed | No active frontend controls, feedback endpoint, or feedback POST calls found. | Add static regression checks to keep it removed. |
| Teaching skill | implemented | Bounded local teaching renderer covers finding risk/remediation and private key concepts without exposing secrets. | Expand topic templates over time. |
| Observability/audit | partial | Core audit fields exist; teaching metadata and tasks_dropped support added. Some older branches still log fewer fields. | Normalize all branch audit calls in a later cleanup. |

