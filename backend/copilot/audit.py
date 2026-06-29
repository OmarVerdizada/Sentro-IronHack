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
    *,
    task_type: str | None = None,
    provider_planning_called: bool = False,
    provider_final_called: bool = False,
    final_answer_mode: str | None = None,
    provider_call_count: int | None = None,
    translator_called: bool | None = None,
    is_compound: bool | None = None,
    workflow_step_count: int | None = None,
    skill_names: list[str] | None = None,
    fallback_used: bool | None = None,
    error_type: str | None = None,
    elapsed_ms_total: int | None = None,
    elapsed_ms_planner: int | None = None,
    elapsed_ms_tools: int | None = None,
    elapsed_ms_workflow: int | None = None,
    elapsed_ms_provider_planning: int | None = None,
    elapsed_ms_provider_final: int | None = None,
    elapsed_ms_translation: int | None = None,
    elapsed_ms_rendering: int | None = None,
    teaching_mode: bool | None = None,
    teaching_topic: str | None = None,
    tasks_dropped: list[str] | None = None,
) -> None:
    entry = {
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
    }
    if task_type is not None:
        entry["task_type"] = task_type
    entry["provider_planning_called"] = bool(provider_planning_called)
    entry["provider_final_called"] = bool(provider_final_called)
    if final_answer_mode is not None:
        entry["final_answer_mode"] = final_answer_mode
    if provider_call_count is not None:
        entry["provider_call_count"] = provider_call_count
    if translator_called is not None:
        entry["translator_called"] = translator_called
    if is_compound is not None:
        entry["is_compound"] = is_compound
    if workflow_step_count is not None:
        entry["workflow_step_count"] = workflow_step_count
    if skill_names is not None:
        entry["skill_names"] = skill_names
    if fallback_used is not None:
        entry["fallback_used"] = fallback_used
    if error_type is not None:
        entry["error_type"] = error_type
    if elapsed_ms_total is not None:
        entry["elapsed_ms_total"] = elapsed_ms_total
    if elapsed_ms_planner is not None:
        entry["elapsed_ms_planner"] = elapsed_ms_planner
    if elapsed_ms_tools is not None:
        entry["elapsed_ms_tools"] = elapsed_ms_tools
    if elapsed_ms_workflow is not None:
        entry["elapsed_ms_workflow"] = elapsed_ms_workflow
    if elapsed_ms_provider_planning is not None:
        entry["elapsed_ms_provider_planning"] = elapsed_ms_provider_planning
    if elapsed_ms_provider_final is not None:
        entry["elapsed_ms_provider_final"] = elapsed_ms_provider_final
    if elapsed_ms_translation is not None:
        entry["elapsed_ms_translation"] = elapsed_ms_translation
    if elapsed_ms_rendering is not None:
        entry["elapsed_ms_rendering"] = elapsed_ms_rendering
    if teaching_mode is not None:
        entry["teaching_mode"] = teaching_mode
    if teaching_topic is not None:
        entry["teaching_topic"] = _safe_text(teaching_topic, 80)
    if tasks_dropped is not None:
        entry["tasks_dropped"] = [_safe_text(item, 120) for item in tasks_dropped[:10]]
    audit(
        principal.tenant_id,
        principal.subject,
        "copilot.chat",
        entry,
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
