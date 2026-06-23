from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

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


@router.post("/tools/search-findings")
async def debug_search_findings(payload: ChatRequest, principal: Principal = Depends(require_role("analyst"))) -> dict:
    result = await search_findings(principal, payload.message, scan_id=payload.scan_id)
    return result.model_dump()
