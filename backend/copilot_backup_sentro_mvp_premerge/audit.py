from __future__ import annotations

from backend.security import Principal
from backend.store import audit


def _safe_text(value: str | None, limit: int = 300) -> str:
    text = str(value or "")
    text = text.replace("\\", "/")
    text = text.split("/")[-1] if (":/" in text or text.startswith("/")) else text
    for marker in ("password=", "api_key=", "apikey=", "secret=", "token="):
        lowered = text.lower()
        index = lowered.find(marker)
        if index >= 0:
            end = text.find(" ", index)
            end = len(text) if end < 0 else end
            text = f"{text[:index]}{marker}[REDACTED]{text[end:]}"
    return text[:limit]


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


async def log_plan_fixup(principal: Principal, payload: dict) -> None:
    audit(
        principal.tenant_id,
        principal.subject,
        "copilot.plan_fixup",
        {
            "event": "copilot_plan_fixup",
            "conversation_id": _safe_text(payload.get("conversation_id"), 120),
            "message_id": _safe_text(payload.get("message_id"), 120),
            "original_llm_task_type": _safe_text(payload.get("original_llm_task_type"), 80),
            "fixed_task_type": _safe_text(payload.get("fixed_task_type"), 80),
            "trigger": _safe_text(payload.get("trigger"), 160),
            "target_entity": _safe_text(payload.get("target_entity"), 160),
        },
    )


async def log_feedback(principal: Principal, payload: dict) -> None:
    audit(
        principal.tenant_id,
        principal.subject,
        "copilot.feedback",
        {
            "message_id": _safe_text(payload.get("message_id"), 120),
            "conversation_id": _safe_text(payload.get("conversation_id"), 120),
            "rating": _safe_text(payload.get("rating"), 20),
            "task_type": _safe_text(payload.get("task_type"), 80),
            "comment": _safe_text(payload.get("comment"), 300),
        },
    )
