from __future__ import annotations

import time
import json
from collections.abc import AsyncIterator
from typing import Awaitable, Callable

from backend.copilot import audit, memory, tools
from backend.copilot.followup import answer_followup, clarification, detect_followup, has_usable_context
from backend.copilot.guardrails import (
    GuardrailError,
    clean_answer_text,
    clean_language_boilerplate,
    fallback_answer,
    is_bad_visible_answer,
    validate_input,
    validate_output,
)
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


def _requested_limit(message: str, default: int = 10) -> int:
    words = normalize_message(message).replace("-", " ").replace(".", " ").split()
    for word in words:
        if word.isdigit():
            return max(1, min(int(word), 25))
    return default


def _asset_hint(message: str) -> str:
    for sep in ('"', "'", "`"):
        if sep in message:
            parts = message.split(sep)
            if len(parts) >= 3 and parts[1].strip():
                return parts[1].strip()
    return message.strip()


def _previous_was_critical_alerts(context: dict | None) -> bool:
    if not context:
        return False
    tools_used = set(context.get("last_tool_names") or [])
    return (
        context.get("last_intent") in {"critical_alerts", "alert_summary"}
        or bool(tools_used & {"get_findings_by_severity", "get_recent_alerts"})
    )


def _is_limit_correction(message: str) -> bool:
    normalized = normalize_message(message).replace(".", " ").replace(",", " ")
    words = set(normalized.split())
    has_number = any(word.isdigit() for word in words)
    return has_number and (
        len(words) <= 6
        or "dedim" in words
        or "not" in words
        or "yox" in words
        or "critical" in words
        or "alert" in words
    )


def _is_english_switch(message: str) -> bool:
    normalized = normalize_message(message)
    return any(phrase in normalized for phrase in ("ingilis dilinde danisaq", "english dilinde danisaq", "switch to english", "lets speak english", "let us speak english"))


def _with_language_preference(context: dict | None, principal: Principal, conversation_id: str, language: str) -> dict:
    next_context = dict(context or {})
    next_context.update(
        {
            "version": 1,
            "conversation_id": conversation_id,
            "tenant_id": principal.tenant_id,
            "user_id": principal.subject,
            "last_language": language,
            "language_preference": language,
        }
    )
    return next_context


async def execute_tools(intent: IntentResult, principal: Principal, message: str, scan_id: str | None) -> list[ToolResult]:
    results: list[ToolResult] = []
    no_evidence = 0
    requested_limit = _requested_limit(message)
    for tool_name in INTENT_TOOL_MAP[intent.intent]:
        try:
            if tool_name == "get_scan_history":
                result = await tools.get_scan_history(principal)
            elif tool_name == "get_scan_report":
                result = await tools.get_scan_report(principal, scan_id)
            elif tool_name == "search_findings":
                severity = [_severity_from_message(message)] if _severity_from_message(message) else None
                result = await tools.search_findings(principal, message, severity=severity, scan_id=scan_id, limit=requested_limit)
            elif tool_name == "get_findings_by_severity":
                severity_value = _severity_from_message(message) or ("CRITICAL" if intent.intent == "alert_summary" else None)
                if not severity_value:
                    continue
                result = await tools.get_findings_by_severity(principal, severity_value, limit=requested_limit)
            elif tool_name == "explain_risk_for_asset":
                result = await tools.explain_risk_for_asset(principal, _asset_hint(message))
            elif tool_name == "generate_remediation_summary":
                result = await tools.generate_remediation_summary(principal, scan_id)
            elif tool_name == "search_audit_events":
                result = await tools.search_audit_events(principal, message)
            elif tool_name == "get_recent_alerts":
                try:
                    result = await tools.get_recent_alerts(principal, limit=requested_limit)
                except NoEvidenceError:
                    severity_value = _severity_from_message(message)
                    if not severity_value:
                        raise
                    fallback = await tools.get_findings_by_severity(principal, severity_value, limit=requested_limit)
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


def _payload(result: ToolResult) -> dict:
    try:
        data = json.loads(result.content)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip().startswith("{"):
        try:
            unwrapped = json.loads(summary)
        except json.JSONDecodeError:
            return data
        if isinstance(unwrapped, dict):
            if data.get("viewer_notice"):
                unwrapped["viewer_notice"] = data.get("viewer_notice")
            return unwrapped
    return data


def _critical_payload(tool_results: list[ToolResult]) -> dict | None:
    findings = None
    alerts = []
    for result in tool_results:
        payload = _payload(result)
        if result.tool_name == "get_findings_by_severity" and payload.get("results"):
            findings = payload
        if payload.get("alerts"):
            alerts.extend(payload.get("alerts") or [])
    if findings:
        findings["alert_summary_count"] = len(alerts)
        return findings
    if alerts:
        return {"result_type": "alerts", "count": len(alerts), "results": alerts, "alert_summary_count": len(alerts)}
    return None


def _render_critical_findings(tool_results: list[ToolResult], language: str, requested_limit: int, repair: bool = False) -> str | None:
    payload = _critical_payload(tool_results)
    if not payload:
        return None
    items = payload.get("results") or []
    if not items:
        return None
    total = int(payload.get("count") or len(items))
    shown = min(len(items), requested_limit)
    scan_id = payload.get("scan_id") or "latest scan"
    uses_findings = str(payload.get("result_type", "")).endswith("_findings") or "note_codes" in payload
    lines: list[str] = []
    if repair and language == "en":
        lines.append("You are right to be frustrated. I re-checked the latest scan and returned the requested critical findings below.")
    if uses_findings:
        if language == "az":
            lines.append("Mövcud datada bunlar ayrıca alert obyekti kimi yox, critical finding/fayl kimi saxlanılır.")
            if payload.get("alert_summary_count"):
                lines.append(f"{payload.get('alert_summary_count')} alert summary row var, amma son scan {total} critical finding/fayl saxlayır.")
            lines.append(f"Scan yoxlandı: {scan_id}. Ümumi critical findings/fayllar: {total}. Göstərilən {shown}.")
        else:
            lines.append("The current data stores these as critical findings/files, not separate alert objects.")
            if payload.get("alert_summary_count"):
                lines.append(f"There are {payload.get('alert_summary_count')} alert summary rows, but the latest scan contains {total} critical findings/files.")
            lines.append(f"Scan checked: {scan_id}. Total critical findings/files: {total}. Showing {shown}.")
    else:
        lines.append(f"Scan checked: {scan_id}. Total critical alerts: {total}. Showing {shown}.")
    lines.append("")
    for index, item in enumerate(items[:requested_limit], 1):
        name = item.get("name") or item.get("path") or item.get("title") or "unknown item"
        severity = item.get("severity") or item.get("risk") or "CRITICAL"
        risk_score = item.get("risk_score") or "n/a"
        findings = item.get("findings") if isinstance(item.get("findings"), list) else []
        risk_type = ""
        if findings:
            types = [str(finding.get("type")) for finding in findings[:2] if isinstance(finding, dict) and finding.get("type")]
            if types:
                risk_type = f", type {', '.join(types)}"
        lines.append(f"{index}. {name} - severity {severity}, risk score {risk_score}{risk_type}")
    return "\n".join(lines)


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
    if any(result.tool_name == "get_findings_by_severity" for result in tool_results) and "alert" in normalize_message(message):
        rendered = _render_critical_findings(tool_results, metadata.language, _requested_limit(message, 5))
        if rendered:
            return rendered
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
    if not is_bad_visible_answer(answer, metadata.language):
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
    return retry if not is_bad_visible_answer(retry, metadata.language) else fallback_answer(metadata.language)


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
        if _is_english_switch(message):
            intent_value = "language_switch"
            answer = "Of course, we can continue in English."
            next_session_state = _with_language_preference(session_state, principal, conv_id, "en")
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, "en")
            return ChatResponse(answer=answer, intent=intent_value, language="en", sources=[], tools_used=[], conversation_id=conv_id, session_context_summary=_session_summary(next_session_state))
        if _previous_was_critical_alerts(session_state) and (_is_limit_correction(message) or metadata.intent == "complaint_or_misunderstanding"):
            intent_value = "critical_alerts_repair" if metadata.intent == "complaint_or_misunderstanding" else "alert_summary"
            tool_results = await execute_tools(IntentResult(intent="alert_summary"), principal, message, scan_id)
            used_tools = [result.tool_name for result in tool_results]
            sources = _sources(tool_results)
            answer = _render_critical_findings(tool_results, metadata.language, _requested_limit(message, 5), repair=metadata.intent == "complaint_or_misunderstanding")
            if not answer:
                answer = fallback_answer(metadata.language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
            next_session_state = build_context(principal, conv_id, "alert_summary", metadata.language, tool_results, answer)
            await save_session_context(principal, conv_id, next_session_state)
            await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results), len(answer), int((time.perf_counter() - start) * 1000), len(sources), None, metadata.language)
            return ChatResponse(answer=answer, intent=intent_value, language=metadata.language, sources=sources, tools_used=used_tools, conversation_id=conv_id, session_context_summary=_session_summary(next_session_state))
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
        if _is_english_switch(message):
            intent_value = "language_switch"
            answer = "Of course, we can continue in English."
            next_session_state = _with_language_preference(session_state, principal, conv_id, "en")
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, "en")
            yield {"type": "token", "content": answer}
            yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": "en", "sources": [], "tools_used": [], "session_context_summary": _session_summary(next_session_state)}
            return
        if _previous_was_critical_alerts(session_state) and (_is_limit_correction(message) or metadata.intent == "complaint_or_misunderstanding"):
            intent_value = "critical_alerts_repair" if metadata.intent == "complaint_or_misunderstanding" else "alert_summary"
            tool_results = await execute_tools(IntentResult(intent="alert_summary"), principal, message, scan_id)
            used_tools = [result.tool_name for result in tool_results]
            sources = _sources(tool_results)
            answer = _render_critical_findings(tool_results, metadata.language, _requested_limit(message, 5), repair=metadata.intent == "complaint_or_misunderstanding") or fallback_answer(metadata.language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
            next_session_state = build_context(principal, conv_id, "alert_summary", metadata.language, tool_results, answer)
            await save_session_context(principal, conv_id, next_session_state)
            await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results), len(answer), int((time.perf_counter() - start) * 1000), len(sources), None, metadata.language)
            yield {"type": "token", "content": answer}
            yield {"type": "message_end", "conversation_id": conv_id, "intent": intent_value, "language": metadata.language, "sources": [source.model_dump() for source in sources], "tools_used": used_tools, "session_context_summary": _session_summary(next_session_state)}
            return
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
        elif any(result.tool_name == "get_findings_by_severity" for result in tool_results) and "alert" in normalize_message(message):
            answer = _render_critical_findings(tool_results, metadata.language, _requested_limit(message, 5)) or fallback_answer(metadata.language)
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
