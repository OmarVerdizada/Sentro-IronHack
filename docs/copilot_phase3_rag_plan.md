# Copilot Phase 3 RAG / pgvector Plan

## Why RAG Is Deferred

RAG is deferred because the current Copilot can answer core DSPM questions from structured backend data, deterministic tools, session context, and local Ollama fallback. Adding embeddings now would increase storage, migration, security, and operational complexity. Phase 3 should happen only after the deterministic planner, workflow executor, report generation, and audit model are stable.

## Data To Embed

- Findings: sanitized finding metadata, severity, risk type, scan ID, and stable safe identifiers.
- Scan summaries: aggregate counts, posture summaries, scan timestamps, and deltas.
- Remediation notes: approved remediation templates and previous remediation outcomes.
- Previous reports: sanitized report summaries, not full sensitive content.
- Audit logs if safe: only high-level action metadata, never raw prompts, secrets, tokens, or file contents.

## Embedding Model

Use a local/offline multilingual embedding model such as `multilingual-e5-small` if already approved for the project runtime. Do not add remote embedding APIs by default.

## Storage

Use PostgreSQL with `pgvector` in Phase 3. Keep tenant ID and document type as first-class indexed fields. Do not store embeddings in the current SQLite audit/session store.

## Use Cases

- Find findings similar to this.
- What did we do last time this happened?
- Show recurring `private_key` exposure over time.
- Which remediation worked before?
- Retrieve previous executive summaries for similar scan deltas.

## Security

- Do not embed raw secrets, private keys, JWTs, passwords, connection strings, or API keys.
- Redact file contents before embedding.
- Do not embed local absolute paths.
- Enforce tenant isolation in every vector query.
- Store source metadata separately from raw evidence.
- Add audit events for vector searches without logging query-sensitive content.

## Migration Plan

1. Schema: add `copilot_knowledge_documents` and `copilot_vector_chunks` with `tenant_id`, `source_type`, `source_id`, `chunk_hash`, `redaction_version`, and vector columns.
2. Indexing job: background job sanitizes eligible records, chunks summaries, computes embeddings locally, and writes idempotently.
3. Query API: bounded retrieval endpoint available only to Copilot service, not exposed as arbitrary user search.
4. Prompt integration: retrieved chunks become evidence blocks with strict no-hallucination fallback.
5. Tests: tenant isolation, redaction, no raw secrets, no absolute paths, deterministic fallback when vector store is unavailable.

