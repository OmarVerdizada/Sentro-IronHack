from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from backend.copilot.artifacts import artifact_file
from backend.copilot.llm_client import OLLAMA_MODEL, check_ollama
from backend.copilot.memory import list_conversations, load_full_conversation
from backend.copilot.schemas import ChatRequest, ChatResponse, HealthResponse
from backend.copilot.service import handle_chat, stream_chat
from backend.copilot.tools import search_findings
from backend.security import Principal, require_role
from backend.store import db_path


COPILOT_VERSION = "0.1.0-mvp"

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, principal: Principal = Depends(require_role("viewer"))) -> ChatResponse:
    return await handle_chat(payload.message, principal, payload.conversation_id, payload.scan_id)


@router.post("/stream")
async def stream(payload: ChatRequest, principal: Principal = Depends(require_role("viewer"))) -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        async for event in stream_chat(payload.message, principal, payload.conversation_id, payload.scan_id):
            event_name = str(event.pop("event", event.get("type", "message")))
            yield f"event: {event_name}\n"
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/health", response_model=HealthResponse)
async def health(_: Principal = Depends(require_role("viewer"))) -> HealthResponse:
    ollama_ok = await check_ollama()
    storage_ok = db_path().parent.exists()
    return HealthResponse(
        status="ok" if ollama_ok and storage_ok else "degraded" if storage_ok else "down",
        ollama="ok" if ollama_ok else "unreachable",
        storage="ok" if storage_ok else "error",
        model=OLLAMA_MODEL,
        version=COPILOT_VERSION,
    )


@router.get("/conversations")
async def conversations(principal: Principal = Depends(require_role("viewer"))) -> dict:
    return {"conversations": await list_conversations(principal.tenant_id)}


@router.get("/conversations/{conversation_id}")
async def conversation_detail(conversation_id: str, principal: Principal = Depends(require_role("viewer"))) -> dict:
    return {"conversation_id": conversation_id, "messages": await load_full_conversation(principal.tenant_id, conversation_id)}


@router.get("/artifacts/{artifact_id}")
async def download_artifact(artifact_id: str, format: str = "pdf", principal: Principal = Depends(require_role("viewer"))) -> FileResponse:
    if format not in ("pdf", "html"):
        raise HTTPException(status_code=400, detail="Invalid format. Use 'pdf' or 'html'.")
    artifact = artifact_file(principal, artifact_id, format)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Copilot artifact was not found.")
    path, metadata = artifact
    media_type = "text/html; charset=utf-8" if format == "html" else str(metadata.get("media_type") or "application/octet-stream")
    filename = str(metadata.get("filename") or "copilot_artifact.pdf")
    if format == "html":
        filename = filename.replace(".pdf", ".html")
    return FileResponse(path, media_type=media_type, filename=filename)


@router.post("/tools/search-findings")
async def debug_search_findings(
    payload: ChatRequest,
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    """Debug endpoint for searching findings — gated behind COPILOT_ENABLE_DEBUG_TOOLS."""
    if not os.getenv("COPILOT_ENABLE_DEBUG_TOOLS", "").lower() in ("1", "true", "yes"):
        raise HTTPException(status_code=403, detail="Debug tools are disabled")

    try:
        result = await search_findings(principal, payload.message, scan_id=payload.scan_id)
        from backend.copilot.guardrails import clean_answer_text, LEAKED_INTERNAL_TEXT_RE, CREDENTIAL_RE, TENANT_RE
        content = str(result.content)
        content = clean_answer_text(content)
        tenant_id = principal.tenant_id
        def redact_other_tenants(match):
            val = match.group(0)
            return val if val == tenant_id else "[REDACTED]"
        content = TENANT_RE.sub(redact_other_tenants, content)
        content = CREDENTIAL_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", content)
        content = LEAKED_INTERNAL_TEXT_RE.sub("[internal text removed]", content)
        result.content = content
        return result.model_dump()
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc)) from exc
