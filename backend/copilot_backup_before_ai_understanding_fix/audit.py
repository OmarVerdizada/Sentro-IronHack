from __future__ import annotations

from backend.security import Principal
from backend.store import audit


async def log_interaction(
    principal: Principal,
    conversation_id: str,
    query_length: int,
    intent: str,
    tools_used: list[str],
    tool_result_counts: dict[str, int],
    response_length: int,
    response_time_ms: int,
    sources_count: int,
    error: str | None,
    language: str | None = None,
) -> None:
    audit(
        principal.tenant_id,
        principal.subject,
        "copilot.chat",
        {
            "conversation_id": conversation_id,
            "query_length": query_length,
            "intent": intent,
            "language": language,
            "tools_used": tools_used,
            "tool_result_counts": tool_result_counts,
            "response_length": response_length,
            "response_time_ms": response_time_ms,
            "sources_count": sources_count,
            "error": error,
        },
    )
