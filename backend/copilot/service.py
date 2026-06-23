from __future__ import annotations

import time
import json
from collections.abc import AsyncIterator
from typing import Awaitable, Callable

from backend.copilot import audit, memory, tools
from backend.copilot.followup import answer_followup, clarification, detect_followup, has_usable_context
from backend.copilot.guardrails import GuardrailError, clean_answer_text, clean_language_boilerplate, fallback_answer, has_wrong_language_boilerplate, validate_input, validate_output
from backend.copilot.language import LanguageIntent, analyze_message, normalize_message
from backend.copilot.llm_client import LLMError, call_ollama, stream_ollama
from backend.copilot.prompts import (
    INTENT_TOOL_MAP,
    ContextBuilder,
    ContextTooLargeError,
    build_answer_messages,
    build_general_chat_messages,
)
from backend.copilot.schemas import ChatResponse, IntentResult, SourceRef, ToolResult
from backend.copilot.session_context import build_context, save_session_context, load_session_context
from backend.copilot.tools import NoEvidenceError, ToolError, role_filter
from backend.security import Principal


class CopilotError(Exception):
    def __init__(self, message: str, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


ToolCallable = Callable[..., Awaitable[ToolResult]]

TOOL_REGISTRY: dict[str, ToolCallable] = {
    "get_executive_dashboard": tools.get_executive_dashboard,
    "get_scan_history": tools.get_scan_history,
    "get_scan_report": tools.get_scan_report,
    "search_findings": tools.search_findings,
    "get_findings_by_severity": tools.get_findings_by_severity,
    "get_high_risk_assets": tools.get_high_risk_assets,
    "explain_risk_for_asset": tools.explain_risk_for_asset,
    "get_recent_alerts": tools.get_recent_alerts,
    "search_audit_events": tools.search_audit_events,
    "generate_remediation_summary": tools.generate_remediation_summary,
}


def _heuristic_intent(message: str) -> IntentResult:
    text = normalize_message(message)
    if any(term in text for term in ("audit", "who started", "login", "user action")):
        return IntentResult(intent="audit_query")
    if any(term in text for term in ("remediation", "remediate", "fix", "recommend", "what should i do now", "what next")):
        return IntentResult(intent="remediation_advice")
    if any(term in text for term in ("alert", "alerts", "alertleri", "alertlerin")):
        return IntentResult(intent="alert_summary")
    if any(term in text for term in ("why", "asset", "risky", "risk assets", "high risk assets", "assetleri", "fayllar", "files", "top 5")):
        return IntentResult(intent="asset_risk")
    if any(term in text for term in ("finding", "findings", "critical", "high", "medium", "low", "pii", "secret", "password")):
        return IntentResult(intent="finding_search")
    if any(term in text for term in ("summary", "dashboard", "posture", "latest scan", "son scan", "netice", "xulase")):
        return IntentResult(intent="executive_summary")
    return IntentResult(intent="general")


async def classify_intent(message: str) -> IntentResult:
    # Task 1 keeps intent routing deterministic so no-data fallback does not
    # depend on local model availability. The LLM is still used for final
    # grounded answer generation when DSPM evidence exists.
    return _heuristic_intent(message)


def _severity_from_message(message: str) -> str | None:
    lowered = message.lower()
    for severity in ("critical", "high", "medium", "low"):
        if severity in lowered:
            return severity.upper()
    return None


def _asset_hint(message: str) -> str:
    for sep in ('"', "'", "`"):
        if sep in message:
            parts = message.split(sep)
            if len(parts) >= 3 and parts[1].strip():
                return parts[1].strip()
    return message.strip()


async def execute_tools(intent: IntentResult, principal: Principal, message: str, scan_id: str | None) -> list[ToolResult]:
    results: list[ToolResult] = []
    no_evidence = 0
    for tool_name in INTENT_TOOL_MAP[intent.intent]:
        try:
            if tool_name == "get_scan_history":
                result = await tools.get_scan_history(principal)
            elif tool_name == "get_scan_report":
                if not scan_id:
                    continue
                result = await tools.get_scan_report(principal, scan_id)
            elif tool_name == "search_findings":
                severity = [_severity_from_message(message)] if _severity_from_message(message) else None
                result = await tools.search_findings(principal, message, severity=severity, scan_id=scan_id)
            elif tool_name == "get_findings_by_severity":
                severity_value = _severity_from_message(message)
                if not severity_value:
                    continue
                result = await tools.get_findings_by_severity(principal, severity_value)
            elif tool_name == "explain_risk_for_asset":
                result = await tools.explain_risk_for_asset(principal, _asset_hint(message))
            elif tool_name == "generate_remediation_summary":
                result = await tools.generate_remediation_summary(principal, scan_id)
            elif tool_name == "search_audit_events":
                result = await tools.search_audit_events(principal, message)
            elif tool_name == "get_recent_alerts":
                try:
                    result = await tools.get_recent_alerts(principal)
                except NoEvidenceError:
                    severity_value = _severity_from_message(message)
                    if not severity_value:
                        raise
                    fallback = await tools.get_findings_by_severity(principal, severity_value)
                    try:
                        fallback_payload = json.loads(fallback.content)
                    except json.JSONDecodeError:
                        fallback_payload = {"summary": fallback.content}
                    content = json.dumps(
                        {
                            "requested_alerts_but_using_findings": True,
                            "note_code": "findings_files_not_separate_alert_objects",
                            "severity": severity_value,
                            "findings_context": fallback_payload,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    result = ToolResult(tool_name="get_findings_by_severity", content=content, sources=fallback.sources, token_count=len(content.split()))
            elif tool_name == "get_high_risk_assets":
                result = await tools.get_high_risk_assets(principal)
            elif tool_name == "get_executive_dashboard":
                result = await tools.get_executive_dashboard(principal)
            else:
                continue
            results.append(role_filter(result, principal.role))
        except NoEvidenceError:
            no_evidence += 1
            continue
        except ToolError as exc:
            raise CopilotError("A DSPM tool failed while building context.", "TOOL_FAILURE") from exc
    if not results and no_evidence:
        raise NoEvidenceError("No DSPM evidence is available for this question.")
    return results


def _sources(tool_results: list[ToolResult]) -> list[SourceRef]:
    seen: set[tuple] = set()
    merged: list[SourceRef] = []
    for result in tool_results:
        for source in result.sources:
            key = (source.type, source.scan_id, source.path, source.severity, source.risk_score)
            if key not in seen:
                seen.add(key)
                merged.append(source)
    return merged


def _tool_counts(tool_results: list[ToolResult]) -> dict[str, int]:
    return {result.tool_name: len(result.sources) for result in tool_results}


def _session_summary(context: dict | None) -> str | None:
    if not context:
        return None
    parts = []
    if context.get("last_intent"):
        parts.append(f"intent={context.get('last_intent')}")
    if context.get("last_scan_id"):
        parts.append(f"scan={context.get('last_scan_id')}")
    if context.get("last_tool_result_summary"):
        parts.append(str(context.get("last_tool_result_summary")))
    return "; ".join(parts)[:500] if parts else None


async def generate_answer(message: str, tool_results: list[ToolResult], conversation_history: list[dict], metadata: LanguageIntent) -> str:
    if not tool_results:
        return fallback_answer(metadata.language)
    builder = ContextBuilder()
    try:
        context = builder.build(tool_results, conversation_history, message)
        history = builder.history_text(conversation_history)
    except ContextTooLargeError as exc:
        raise CopilotError("Context is too large for the local model.", "CONTEXT_TOO_LARGE") from exc
    if not context.strip():
        return fallback_answer(metadata.language)
    try:
        messages = build_answer_messages(message, context, history, metadata)
        return await _call_ollama_with_language_retry(messages, metadata)
    except LLMError as exc:
        raise CopilotError("Local Ollama model is unavailable.", "MODEL_UNAVAILABLE") from exc


async def generate_general_answer(message: str, conversation_history: list[dict], metadata: LanguageIntent) -> str:
    builder = ContextBuilder()
    history = builder.minimal_history_text(conversation_history)
    try:
        answer = await _call_ollama_with_language_retry(build_general_chat_messages(message, history, metadata), metadata)
    except LLMError as exc:
        raise CopilotError("Local Ollama model is unavailable.", "MODEL_UNAVAILABLE") from exc
    return clean_language_boilerplate(clean_answer_text(answer), metadata.language) or fallback_answer(metadata.language)


async def _call_ollama_with_language_retry(messages: list[dict[str, str]], metadata: LanguageIntent) -> str:
    answer = await call_ollama(messages)
    if not has_wrong_language_boilerplate(answer, metadata.language):
        return answer
    language_name = "Azerbaijani" if metadata.language == "az" else "English"
    retry_messages = [
        *messages,
        {
            "role": "user",
            "content": (
                f"Rewrite the previous answer in {language_name} only. "
                "Remove all wrong-language boilerplate. Keep filenames, scan IDs, counts, and DSPM technical terms unchanged. "
                "No markdown headings and no debug footer."
            ),
        },
    ]
    retry = await call_ollama(retry_messages)
    return retry if not has_wrong_language_boilerplate(retry, metadata.language) else fallback_answer(metadata.language)


async def handle_chat(message: str, principal: Principal, conversation_id: str | None, scan_id: str | None) -> ChatResponse:
    start = time.perf_counter()
    conv_id = conversation_id or memory.new_conversation_id()
    intent_value = "general"
    used_tools: list[str] = []
    sources: list[SourceRef] = []
    try:
        validate_input(message, principal)
        history = await memory.load_history(principal.tenant_id, conv_id)
        metadata = analyze_message(message)
        session_state = await load_session_context(principal, conv_id)
        followup = detect_followup(message)
        if followup:
            intent_value = f"followup_{followup.kind}"
            if has_usable_context(session_state):
                answer = clean_language_boilerplate(clean_answer_text(answer_followup(followup, session_state or {}, metadata)), metadata.language)
            else:
                answer = clarification(metadata)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
            return ChatResponse(answer=answer, intent=intent_value, language=metadata.language, sources=[], tools_used=[], conversation_id=conv_id, session_context_summary=_session_summary(session_state))
        if not metadata.should_use_dspm_tools:
            intent_value = metadata.intent
            answer = await generate_general_answer(message, history, metadata)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
            return ChatResponse(answer=answer, intent=intent_value, language=metadata.language, sources=[], tools_used=[], conversation_id=conv_id)
        intent = await classify_intent(message)
        intent_value = intent.intent
        tool_results = await execute_tools(intent, principal, message, scan_id)
        used_tools = [result.tool_name for result in tool_results]
        answer = await generate_answer(message, tool_results, history, metadata)
        answer = validate_output(answer, principal, tool_results)
        answer = clean_language_boilerplate(answer, metadata.language)
        sources = _sources(tool_results)
        await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
        next_session_state = build_context(principal, conv_id, intent_value, metadata.language, tool_results, answer)
        await save_session_context(principal, conv_id, next_session_state)
        await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results), len(answer), int((time.perf_counter() - start) * 1000), len(sources), None, metadata.language)
        return ChatResponse(answer=answer, intent=intent_value, language=metadata.language, sources=sources, tools_used=used_tools, conversation_id=conv_id, session_context_summary=_session_summary(next_session_state))
    except NoEvidenceError:
        return await _fallback_response(principal, conv_id, message, intent_value, used_tools, start)
    except GuardrailError as exc:
        return await _error_response(principal, conv_id, message, intent_value, used_tools, start, "GUARDRAIL_BLOCKED", str(exc))
    except CopilotError as exc:
        return await _error_response(principal, conv_id, message, intent_value, used_tools, start, exc.error_code, exc.message)


async def _fallback_response(principal: Principal, conversation_id: str, message: str, intent: str, tools_used: list[str], start: float) -> ChatResponse:
    metadata = analyze_message(message)
    answer = fallback_answer(metadata.language)
    await audit.log_interaction(principal, conversation_id, len(message), intent, tools_used, {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
    await memory.save_turn(principal.tenant_id, conversation_id, message, answer, tools_used, [])
    return ChatResponse(answer=answer, intent=intent, language=metadata.language, sources=[], tools_used=tools_used, conversation_id=conversation_id)


async def _error_response(principal: Principal, conversation_id: str, message: str, intent: str, tools_used: list[str], start: float, code: str, error_message: str) -> ChatResponse:
    metadata = analyze_message(message)
    await audit.log_interaction(principal, conversation_id, len(message), intent, tools_used, {}, 0, int((time.perf_counter() - start) * 1000), 0, code, metadata.language)
    return ChatResponse(answer=None, intent=intent, language=metadata.language, sources=[], tools_used=tools_used, conversation_id=conversation_id, error={"code": code, "message": error_message})


async def stream_chat(message: str, principal: Principal, conversation_id: str | None, scan_id: str | None) -> AsyncIterator[dict]:
    start = time.perf_counter()
    conv_id = conversation_id or memory.new_conversation_id()
    intent_value = "general"
    used_tools: list[str] = []
    answer_parts: list[str] = []
    try:
        validate_input(message, principal)
        history = await memory.load_history(principal.tenant_id, conv_id)
        metadata = analyze_message(message)
        session_state = await load_session_context(principal, conv_id)
        followup = detect_followup(message)
        if followup:
            intent_value = f"followup_{followup.kind}"
            answer = answer_followup(followup, session_state or {}, metadata) if has_usable_context(session_state) else clarification(metadata)
            answer = clean_language_boilerplate(clean_answer_text(answer), metadata.language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
            yield {"type": "token", "content": answer}
            yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": metadata.language, "sources": [], "tools_used": [], "session_context_summary": _session_summary(session_state)}
            return
        if not metadata.should_use_dspm_tools:
            intent_value = metadata.intent
            answer = await generate_general_answer(message, history, metadata)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
            yield {"type": "token", "content": answer}
            yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": metadata.language, "sources": [], "tools_used": []}
            return
        intent = await classify_intent(message)
        intent_value = intent.intent
        for tool_name in INTENT_TOOL_MAP[intent.intent]:
            yield {"type": "tool_start", "tool": tool_name, "message": "Searching DSPM data..."}
        tool_results = await execute_tools(intent, principal, message, scan_id)
        used_tools = [result.tool_name for result in tool_results]
        for tool_name in used_tools:
            yield {"type": "tool_end", "tool": tool_name}
        if not tool_results:
            answer = fallback_answer(metadata.language)
            yield {"type": "token", "content": answer}
        else:
            builder = ContextBuilder()
            context = builder.build(tool_results, history, message)
            history_text = builder.history_text(history)
            async for token in stream_ollama(build_answer_messages(message, context, history_text, metadata)):
                answer_parts.append(token)
                yield {"type": "token", "content": token}
            answer = validate_output("".join(answer_parts), principal, tool_results)
            answer = clean_language_boilerplate(answer, metadata.language)
        sources = _sources(tool_results)
        await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
        next_session_state = build_context(principal, conv_id, intent_value, metadata.language, tool_results, answer)
        await save_session_context(principal, conv_id, next_session_state)
        await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results), len(answer), int((time.perf_counter() - start) * 1000), len(sources), None, metadata.language)
        yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": metadata.language, "sources": [source.model_dump() for source in sources], "tools_used": used_tools, "session_context_summary": _session_summary(next_session_state)}
    except NoEvidenceError:
        metadata = analyze_message(message)
        answer = fallback_answer(metadata.language)
        await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, metadata.language)
        yield {"type": "token", "content": answer}
        yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": metadata.language, "sources": [], "tools_used": used_tools}
    except GuardrailError as exc:
        metadata = analyze_message(message)
        await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, {}, 0, int((time.perf_counter() - start) * 1000), 0, "GUARDRAIL_BLOCKED", metadata.language)
        yield {"type": "error", "code": "GUARDRAIL_BLOCKED", "message": str(exc)}
    except (CopilotError, LLMError, ContextTooLargeError) as exc:
        code = exc.error_code if isinstance(exc, CopilotError) else "MODEL_UNAVAILABLE"
        message_text = exc.message if isinstance(exc, CopilotError) else "Copilot streaming failed."
        metadata = analyze_message(message)
        await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, {}, 0, int((time.perf_counter() - start) * 1000), 0, code, metadata.language)
        yield {"type": "error", "code": code, "message": message_text}
