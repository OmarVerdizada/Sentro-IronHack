from __future__ import annotations

import asyncio
import time
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Awaitable, Callable

from backend.copilot import audit, memory, tools
from backend.copilot.artifacts import ArtifactError, create_report_artifact
from backend.copilot.az_canned import get_canned_response
from backend.copilot.skill_registry import DSPM_SKILL_REGISTRY, skill_for_task, is_deterministic_skill
from backend.copilot.skill_renderers import SKILL_RENDERERS, get_renderer
from backend.copilot.workflow import WorkflowPlan, WorkflowStep, plan_workflow, is_compound_request
from backend.copilot.workflow_executor import (
    StepResult, WorkflowResult, combine_step_answers,
    merge_sources, merge_tools_used, resolve_step_dependency,
)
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
from backend.copilot.language_detector import (
    is_azerbaijani_capability_question,
    is_explicit_azerbaijani_switch,
    is_explicit_english_switch,
)
from backend.copilot.llm_client import LLMError, call_ollama
from backend.copilot.planner import RoutePlan, plan_request, requested_limit as planner_requested_limit
from backend.copilot.prompts import (
    INTENT_TOOL_MAP,
    ContextBuilder,
    ContextTooLargeError,
    build_answer_messages,
    build_general_chat_messages,
    build_item_answer_messages,
    to_json_text,
)
from backend.copilot.schemas import ChatResponse, IntentResult, SourceRef, ToolResult
from backend.copilot.session_context import build_context, save_session_context, load_session_context
from backend.copilot.tools import NoEvidenceError, ToolError, role_filter
from backend.copilot.translator import LANGUAGE_CAPABILITY_EN, translate_to_azerbaijani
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
    "get_finding_detail": tools.get_finding_detail,
    "compare_scans": tools.compare_scans,
    "get_finding_history": tools.get_finding_history,
    "get_remediation_status": tools.get_remediation_status,
    "get_severity_distribution": tools.get_severity_distribution,
    "get_compliance_mapping": tools.get_compliance_mapping,
}

_log = logging.getLogger(__name__)
_session_locks: dict[str, asyncio.Lock] = {}
_session_locks_guard = asyncio.Lock()

LIST_TASKS = {"list", "critical_findings_list"}
DETAIL_TASKS = {"details", "critical_finding_details"}
REMEDIATION_TASKS = {"remediation", "critical_finding_remediation"}
RISK_EXPLANATION_TASKS = {"explanation", "critical_finding_risk_explanation"}

RANDOM_FINDING_RISK_ANSWERS: dict[str, str] = {
    "en": (
        "Selected finding: {name}\n"
        "File: {name}\n"
        "Severity: {severity}\n"
        "Risk score: {risk_score}\n"
        "Detected sensitive types: {types}\n\n"
        "It is risky because detected sensitive values may expose credentials or regulated data.\n"
        "Impact: unauthorized access, token misuse, or credential reuse may be possible.\n"
        "Recommendation: restrict access, rotate confirmed exposed secrets or tokens, and re-scan after remediation."
    ),
    "az": (
        "Seçilmiş tapıntı: {name}\n"
        "Fayl: {name}\n"
        "Ciddilik dərəcəsi: {severity}\n"
        "Risk skoru: {risk_score}\n"
        "Aşkarlanan həssas məlumat tipləri: {types}\n\n"
        "Risklidir, çünki aşkarlanan həssas dəyərlər credential-ları və ya tənzimlənən məlumatları ifşa edə bilər.\n"
        "Təsir: icazəsiz giriş, token sui-istifadəsi və ya credential təkrar istifadəsi mümkün ola bilər.\n"
        "Tövsiyə: girişi məhdudlaşdır, təsdiqlənmiş ifşa olunmuş secret və ya token-ləri rotate et və düzəlişdən sonra yenidən skan et."
    ),
}

_CLARIFICATION_ANSWERS: dict[str, str] = {
    "en": "What should I use as the context: a scan, finding, alert, or remediation item?",
    "az": "Nəyi nəzərdə tutduğunu bir az dəqiqləşdir: scan, finding, alert, yoxsa remediation?",
}


def _clarification_answer(language: str) -> str:
    return _CLARIFICATION_ANSWERS.get(language, _CLARIFICATION_ANSWERS["en"])
SELECTED_ITEM_TASKS = DETAIL_TASKS | REMEDIATION_TASKS | RISK_EXPLANATION_TASKS
CORRECTION_TASKS = {"correction", "follow_up_correction", "complaint_repair"}
FUNCTIONAL_TASKS = {"scan_comparison", "finding_history", "compliance_mapping", "severity_distribution", "remediation_status"}
SELECTED_ANSWER_TIMEOUT_SECONDS = 12.0
MODEL_UNAVAILABLE_GENERAL = "The local AI model is temporarily unavailable. Please try again after Ollama is running."


async def _get_session_lock(principal: Principal, conversation_id: str) -> asyncio.Lock:
    key = f"{principal.tenant_id}:{principal.subject}:{conversation_id}"
    async with _session_locks_guard:
        lock = _session_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _session_locks[key] = lock
        return lock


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
    return is_explicit_english_switch(message)


def _metadata_with_answer_language(metadata: LanguageIntent, language: str) -> LanguageIntent:
    target = "az" if language == "az" else "en"
    return replace(metadata, language=target, answer_language=target, style=replace(metadata.style, answer_language=target))


def _explicit_language_lock(message: str) -> str | None:
    text = normalize_message(message)
    if any(phrase in text for phrase in ("respond in english", "use english", "speak english", "ingilis dilinde danis", "ingilis dilinde danisaq")):
        return "en"
    if any(phrase in text for phrase in ("azerbaycanca cavab ver", "respond in azerbaijani", "use azerbaijani", "answer in azerbaijani")):
        return "az"
    if "azerbaycan dilinde danis" in text and "bilirsen" not in text and "?" not in message:
        return "az"
    return None


def _resolve_answer_language(message: str, detected_language: str, context: dict | None) -> str:
    explicit_lock = _explicit_language_lock(message)
    if explicit_lock:
        return explicit_lock
    if is_azerbaijani_capability_question(message):
        return "az"
    locked = (context or {}).get("language_preference_locked")
    if locked in {"az", "en"}:
        return locked
    if detected_language in {"az", "en"}:
        return detected_language
    previous = (context or {}).get("answer_language") or (context or {}).get("language_preference")
    if previous in {"az", "en"}:
        return previous
    return "en"


def _language_lock_from_message(message: str) -> str | None:
    return _explicit_language_lock(message)


def _with_language_preference(context: dict | None, principal: Principal, conversation_id: str, language: str, message: str | None = None) -> dict:
    next_context = dict(context or {})
    answer_language = "az" if language == "az" else "en"
    lock = _language_lock_from_message(message or "") if message is not None else None
    previous_lock = next_context.get("language_preference_locked")
    next_context.update(
        {
            "version": 1,
            "conversation_id": conversation_id,
            "tenant_id": principal.tenant_id,
            "user_id": principal.subject,
            "last_language": answer_language,
            "user_language": answer_language,
            "answer_language": answer_language,
            "language_locked": bool(lock or previous_lock in {"az", "en"}),
            "language_preference": answer_language,
        }
    )
    if lock in {"az", "en"}:
        next_context["language_preference_locked"] = lock
    elif previous_lock in {"az", "en"}:
        next_context["language_preference_locked"] = previous_lock
    else:
        next_context.pop("language_preference_locked", None)
    return next_context


def _artifact_lookup_requested(message: str) -> bool:
    text = normalize_message(message)
    return "pdf" in text and any(term in text for term in ("where", "link", "download", "hardadir", "haradadir"))


def _artifact_answer(artifact: dict) -> str:
    return (
        f"Report artifact is ready: {artifact.get('filename')}.\n"
        f"Download: {artifact.get('download_url')}\n"
        f"Source scan: {artifact.get('source_scan_id')}"
    )


def _no_artifact_answer() -> str:
    return "No Copilot PDF artifact has been generated in this conversation yet."


def _raw_evidence_fallback(tool_results: list[ToolResult], task_type: str | None = None) -> str:
    lines = ["Model temporarily unavailable. I can still show the available evidence:", ""]
    for result in tool_results[:3]:
        payload = _payload(result)
        item = payload.get("item") if isinstance(payload.get("item"), dict) else None
        if item:
            lines.append(f"File: {item.get('name') or item.get('path') or 'unknown item'}")
            lines.append(f"Severity: {(item.get('severity') or 'unknown')}")
            lines.append(f"Risk score: {item.get('risk_score') if item.get('risk_score') is not None else 'unknown'}")
            risk_types = [str(finding.get("type")) for finding in item.get("findings") or [] if isinstance(finding, dict) and finding.get("type")]
            if risk_types:
                lines.append(f"Detected types: {', '.join(risk_types[:12])}")
            break
        results = payload.get("results") if isinstance(payload.get("results"), list) else []
        if results:
            lines.append(f"Tool: {result.tool_name}")
            for index, entry in enumerate(results[:5], 1):
                if isinstance(entry, dict):
                    lines.append(
                        f"{index}. {entry.get('name') or entry.get('path') or 'unknown item'} - "
                        f"severity {entry.get('severity') or 'unknown'}, risk score {entry.get('risk_score', 'unknown')}"
                    )
            break
        if payload:
            lines.append(f"Tool: {result.tool_name}")
            lines.append(json.dumps(payload, ensure_ascii=False, default=str)[:900])
            break
    lines.extend(["", "I cannot generate a full explanation until the model is available."])
    return "\n".join(lines).strip()


async def execute_tools(intent: IntentResult, principal: Principal, message: str, scan_id: str | None, requested_limit: int | None = None) -> list[ToolResult]:
    results: list[ToolResult] = []
    no_evidence = 0
    requested_limit = requested_limit or planner_requested_limit(message) or 10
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
                    if any(existing.tool_name == "get_findings_by_severity" for existing in results):
                        continue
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


def _trace_plan(
    conversation_id: str,
    message: str,
    plan: RoutePlan,
    tools_used: list[str] | None = None,
    provider_final_called: bool = False,
    evidence_checked: bool = False,
    final_answer_mode: str = "fallback",
) -> None:
    _log.info(
        "copilot_route_plan conversation_id=%s message=%r provider_planning_called=%s "
        "provider_final_called=%s intent=%s task_type=%s source=%s target_reference=%s "
        "tools_used=%s evidence_checked=%s final_answer_mode=%s",
        conversation_id,
        message[:200],
        plan.provider_planning_called,
        provider_final_called,
        plan.intent,
        plan.task_type,
        plan.source,
        plan.target_reference,
        tools_used or [],
        evidence_checked,
        final_answer_mode,
    )


def _intent_for_plan(plan: RoutePlan, message: str) -> IntentResult:
    if plan.intent == "critical_findings" or plan.task_type in LIST_TASKS | CORRECTION_TASKS:
        return IntentResult(intent="alert_summary")
    if plan.intent == "remediation_advice" or plan.task_type in REMEDIATION_TASKS:
        return IntentResult(intent="remediation_advice")
    if plan.intent in {"asset_risk", "finding_search", "executive_summary", "audit_query", "alert_summary", "general"}:
        return IntentResult(intent=plan.intent)  # type: ignore[arg-type]
    return _heuristic_intent(message)


def _resolve_plan_item(context: dict | None, plan: RoutePlan) -> dict | None:
    target_entity = (plan.target_entity or "").strip()
    if target_entity and context:
        current_item = context.get("current_item") if isinstance(context.get("current_item"), dict) else None
        if current_item:
            names = {
                str(current_item.get("name") or "").lower(),
                str(current_item.get("safe_identifier") or "").lower(),
                str(current_item.get("full_detail_ref") or "").lower(),
                str(current_item.get("detail_ref") or "").lower(),
            }
            if target_entity.lower() in names:
                return current_item
        for item in context.get("last_shown_items") or []:
            names = {
                str(item.get("name") or "").lower(),
                str(item.get("safe_identifier") or "").lower(),
                str(item.get("full_detail_ref") or "").lower(),
                str(item.get("detail_ref") or "").lower(),
            }
            if target_entity.lower() in names:
                return item
    if not context:
        return {"name": target_entity, "safe_identifier": target_entity, "full_detail_ref": target_entity} if target_entity else None
    items = context.get("last_shown_items") or []
    current_item = context.get("current_item") if isinstance(context.get("current_item"), dict) else None
    if current_item and plan.target_reference in {"current_session_item", "that_item"}:
        return current_item
    if not items:
        if current_item:
            return current_item
        return {"name": target_entity, "safe_identifier": target_entity, "full_detail_ref": target_entity} if target_entity else None
    if plan.target_index == -1 or plan.target_reference in {"last_item_from_previous_critical_findings", "last_shown_critical_finding"}:
        return context.get("last_item") or items[-1]
    if plan.target_index and plan.target_index > 0:
        for item in items:
            if int(item.get("index") or 0) == plan.target_index:
                return item
    if plan.target_reference in {"current_session_item", "that_item"}:
        return context.get("current_item") or context.get("last_item") or items[-1]
    return {"name": target_entity, "safe_identifier": target_entity, "full_detail_ref": target_entity} if target_entity else None


def _is_plural_remediation_followup(message: str) -> bool:
    normalized = normalize_message(message).lower()
    plural_signals = (
        "and recommendation", "and recommendations", "and remediation",
        "all of them", "all items", "all three", "all four",
        "hamısı", "hamısına", "bunların", "bunlar üçün",
        "for all", "each of them", "recommendations",
    )
    singular_signals = (
        "first one", "second", "ikinci", "3-cü", "number 2", "number 1",
        "birinci", "ucuncu", "last", "axirinci", "sonuncu",
        "that one", "this one", "onu", "bunu", "hemin",
    )
    has_plural = any(signal in normalized for signal in plural_signals)
    has_singular = any(signal in normalized for signal in singular_signals)
    return has_plural and not has_singular


def _resolve_plan_items(context: dict | None, plan: RoutePlan, message: str) -> list[dict]:
    if not context:
        return []
    items = context.get("last_shown_items") or []
    if not items:
        return []
    if _is_plural_remediation_followup(message) and len(items) > 1:
        return items
    return [items[-1]] if items else []


def _merge_previous_list_context(next_context: dict, previous_context: dict | None) -> dict:
    if not previous_context:
        return next_context
    for key in ("last_result_type", "last_requested_limit", "last_total_count", "last_shown_items", "last_item", "current_item"):
        if previous_context.get(key) and not next_context.get(key):
            next_context[key] = previous_context[key]
    for key in ("language_preference_locked", "language_locked"):
        if previous_context.get(key) and not next_context.get(key):
            next_context[key] = previous_context[key]
    return next_context


def _merge_language_lock(next_context: dict, previous_context: dict | None) -> dict:
    if not previous_context:
        return next_context
    if previous_context.get("language_preference_locked") in {"az", "en"}:
        next_context["language_preference_locked"] = previous_context["language_preference_locked"]
        next_context["language_locked"] = True
    return next_context


async def _selected_item_tool_result(principal: Principal, session_state: dict | None, plan: RoutePlan) -> ToolResult:
    item = _resolve_plan_item(session_state, plan)
    if not item:
        raise NoEvidenceError("No selected finding is available in the current session.")
    identifier = item.get("full_detail_ref") or item.get("safe_identifier") or item.get("name")
    scan_id = session_state.get("last_scan_id") if session_state and not plan.target_entity else None
    return role_filter(await tools.get_finding_detail(principal, str(identifier), scan_id), principal.role)


def _resolve_identifier_for_functional_task(session_state: dict | None, plan: RoutePlan) -> str | None:
    if plan.target_entity:
        return plan.target_entity
    item = _resolve_plan_item(session_state, plan)
    if not item:
        return None
    return str(item.get("full_detail_ref") or item.get("safe_identifier") or item.get("name") or "") or None


async def _functional_tool_result(principal: Principal, session_state: dict | None, plan: RoutePlan, scan_id: str | None) -> ToolResult:
    if plan.task_type == "scan_comparison":
        return role_filter(await tools.compare_scans(principal, plan.requested_limit or 2), principal.role)
    if plan.task_type == "severity_distribution":
        return role_filter(await tools.get_severity_distribution(principal, scan_id), principal.role)
    identifier = _resolve_identifier_for_functional_task(session_state, plan)
    if plan.task_type == "finding_history":
        return role_filter(await tools.get_finding_history(principal, identifier), principal.role)
    if plan.task_type == "remediation_status":
        return role_filter(await tools.get_remediation_status(principal, identifier), principal.role)
    if plan.task_type == "compliance_mapping":
        return role_filter(await tools.get_compliance_mapping(principal, identifier), principal.role)
    raise NoEvidenceError("The requested DSPM capability is not available.")


def _evidence_block(item: dict, scan_id: str | None = None, source: str = "latest scan report") -> list[str]:
    risk_types = item.get("risk_types") or [
        str(finding.get("type"))
        for finding in item.get("findings") or []
        if isinstance(finding, dict) and finding.get("type")
    ]
    return [
        "Evidence:",
        f"- Scan ID: {scan_id or item.get('scan_id') or 'unknown'}",
        f"- Finding: {item.get('name') or item.get('path') or 'unknown'}",
        f"- Severity: {item.get('severity') or 'unknown'}",
        f"- Risk score: {item.get('risk_score') if item.get('risk_score') is not None else 'unknown'}",
        f"- Detected types: {', '.join(risk_types) if risk_types else 'none recorded'}",
        f"- Source: {source}",
    ]


def _render_scan_comparison(payload: dict) -> str:
    latest = payload.get("latest_scan_id") or "latest scan"
    previous = payload.get("previous_scan_id") or "previous scan"
    latest_counts = payload.get("latest_severity_counts") or {}
    previous_counts = payload.get("previous_severity_counts") or {}
    lines = [
        f"Comparison of the last {payload.get('scan_count') or 2} scans:",
        "",
        f"Latest scan: {latest}",
        f"Previous scan: {previous}",
        "",
        f"- Critical findings: {previous_counts.get('CRITICAL', 0)} -> {latest_counts.get('CRITICAL', 0)} ({latest_counts.get('CRITICAL', 0) - previous_counts.get('CRITICAL', 0):+d})",
        f"- High findings: {previous_counts.get('HIGH', 0)} -> {latest_counts.get('HIGH', 0)} ({latest_counts.get('HIGH', 0) - previous_counts.get('HIGH', 0):+d})",
        f"- New findings: {payload.get('new_findings_count', 0)}",
        f"- Resolved findings: {payload.get('resolved_findings_count', 0)}",
        f"- Recurring findings: {payload.get('recurring_findings_count', 0)}",
        f"- New critical findings: {payload.get('new_critical_count', 0)}",
        f"- Resolved critical findings: {payload.get('resolved_critical_count', 0)}",
        f"- Recurring critical findings: {payload.get('recurring_critical_count', 0)}",
    ]
    new_findings = payload.get("new_findings") or []
    if new_findings:
        lines.extend(["", "Top new findings:"])
        for index, item in enumerate(new_findings[:5], 1):
            lines.append(f"{index}. {item.get('name')} - severity {item.get('severity')}, risk score {item.get('risk_score')}")
    return "\n".join(lines)


def _render_finding_history(payload: dict) -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    if payload.get("is_new"):
        status = "This appears to be a new finding in the latest scan history available."
    else:
        status = f"This is a recurring finding. It has appeared before; recurring since {payload.get('recurring_since')}."
    lines = [
        status,
        f"Previous scan IDs: {', '.join(payload.get('previous_scan_ids') or []) or 'none'}",
        "",
        *_evidence_block(item, payload.get("latest_scan_id")),
    ]
    return "\n".join(lines)


def _render_remediation_status(payload: dict) -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    lines = [
        str(payload.get("message") or "I do not have enough scan history to confirm remediation status."),
        "",
        *_evidence_block(item, payload.get("latest_scan_id")),
    ]
    return "\n".join(lines)


def _render_severity_distribution(payload: dict, language: str = "en") -> str:
    counts = payload.get("severity_counts") or {}
    if language == "az":
        lines = [
            "Son skanın ciddilik bölgüsü:",
            "",
            f"Skan: {payload.get('scan_id') or 'son skandakı ən son'}",
            f"- CRITICAL: {counts.get('CRITICAL', 0)}",
            f"- HIGH: {counts.get('HIGH', 0)}",
            f"- MEDIUM: {counts.get('MEDIUM', 0)}",
            f"- LOW: {counts.get('LOW', 0)}",
        ]
        top_types = payload.get("top_risk_types") or []
        if top_types:
            lines.extend(["", "Ən çox rast gəlinən risk növləri:"])
            for item in top_types[:5]:
                lines.append(f"- {item.get('type')}: {item.get('count')}")
        return "\n".join(lines)
    lines = [
        "Latest scan severity distribution:",
        "",
        f"Scan: {payload.get('scan_id') or 'latest scan'}",
        f"- CRITICAL: {counts.get('CRITICAL', 0)}",
        f"- HIGH: {counts.get('HIGH', 0)}",
        f"- MEDIUM: {counts.get('MEDIUM', 0)}",
        f"- LOW: {counts.get('LOW', 0)}",
    ]
    top_types = payload.get("top_risk_types") or []
    if top_types:
        lines.extend(["", "Top risk types:"])
        for item in top_types[:5]:
            lines.append(f"- {item.get('type')}: {item.get('count')}")
    return "\n".join(lines)


def _render_compliance_mapping(payload: dict) -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    frameworks = payload.get("frameworks") if isinstance(payload.get("frameworks"), dict) else {}
    lines = [
        "This finding may indicate compliance risk, but I cannot determine a legal violation from scan data alone.",
        "",
        *_evidence_block(item, item.get("scan_id")),
        "",
        "Possible framework relevance:",
    ]
    if not frameworks:
        lines.append("- No specific framework mapping was found for the detected risk types.")
    else:
        seen: set[str] = set()
        for risk_type, mappings in frameworks.items():
            for mapping in mappings or []:
                key = f"{mapping}:{risk_type}"
                if key in seen:
                    continue
                seen.add(key)
                lines.append(f"- {mapping}: related to detected type {risk_type}")
    lines.append("This is not legal advice.")
    return "\n".join(lines)


def _render_functional_answer(result: ToolResult, task_type: str) -> str:
    payload = _payload(result)
    if task_type == "scan_comparison":
        return _render_scan_comparison(payload)
    if task_type == "finding_history":
        return _render_finding_history(payload)
    if task_type == "remediation_status":
        return _render_remediation_status(payload)
    if task_type == "severity_distribution":
        return _render_severity_distribution(payload)
    if task_type == "compliance_mapping":
        return _render_compliance_mapping(payload)
    return fallback_answer("en")


def _deterministic_item_answer(result: ToolResult, language: str, task_type: str) -> str:
    payload = _payload(result)
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    name = item.get("name") or item.get("path") or "unknown item"
    severity = item.get("severity") or "unknown"
    score = item.get("risk_score") if item.get("risk_score") is not None else "unknown"
    risk_types = [str(finding.get("type")) for finding in item.get("findings") or [] if isinstance(finding, dict) and finding.get("type")]
    if language == "az":
        lines = [f"Seçilmiş finding: {name}", f"Severity: {severity}", f"Risk score: {score}"]
        if risk_types:
            lines.append(f"Aşkarlanan sensitive types: {', '.join(risk_types)}")
        if task_type in REMEDIATION_TASKS:
            lines.append("Tövsiyə: access-i məhdudlaşdır, təsdiqlənmiş secret/key/token dəyərlərini rotate et və remediation-dan sonra yenidən scan et.")
        else:
            lines.append("Əlavə sahələr mövcud evidence daxilində yoxdursa, onları uydurmuram.")
        return "\n".join(lines)
    lines = [f"Selected finding: {name}", f"Severity: {severity}", f"Risk score: {score}"]
    if risk_types:
        lines.append(f"Detected sensitive types: {', '.join(risk_types)}")
    if task_type in REMEDIATION_TASKS:
        lines.append("Recommended next step: restrict access, rotate confirmed exposed keys/tokens, and re-scan after remediation.")
    elif task_type in RISK_EXPLANATION_TASKS:
        lines.append("Why it matters: detected sensitive values may expose credentials or regulated data.")
        lines.append("Impact: unauthorized access, token misuse, or credential reuse may be possible.")
        lines.append("Next steps: restrict access, rotate confirmed exposed secrets or tokens, and re-scan after remediation.")
    else:
        lines.append("Unavailable fields are not inferred beyond the provided evidence.")
    return "\n".join(lines)


def _ensure_item_header(answer: str, result: ToolResult, language: str) -> str:
    payload = _payload(result)
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    name = str(item.get("name") or item.get("path") or "").strip()
    severity = str(item.get("severity") or "").strip()
    score = item.get("risk_score")
    if not name or name in answer:
        return answer
    if language == "az":
        header = [f"Fayl: {name}"]
    else:
        header = [f"File: {name}"]
    if severity and severity not in answer:
        header.append(f"Severity: {severity}")
    if score is not None and str(score) not in answer:
        header.append(f"Risk score: {score}")
    return "\n".join(header + ["", answer]).strip()


def _ensure_structured_evidence_block(answer: str, result: ToolResult) -> str:
    if "Evidence:" in answer:
        return answer
    payload = _payload(result)
    item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
    if not item:
        return answer
    block = "\n".join(_evidence_block(item, payload.get("scan_id") or item.get("scan_id")))
    return f"{answer.strip()}\n\n{block}".strip()


def _looks_like_full_critical_list(answer: str) -> bool:
    text = clean_answer_text(answer).lower()
    if text.startswith("the current data stores these as critical findings/files"):
        return True
    if text.startswith("mövcud datada bunlar ayrıca alert obyekti kimi yox"):
        return True
    if "scan checked:" in text and re.search(r"(?m)^\s*1\.\s+.+\n\s*2\.\s+", text):
        return True
    return False


async def _finalize_visible_answer(canonical_answer: str, target_language: str) -> str:
    cleaned = clean_language_boilerplate(clean_answer_text(canonical_answer), "en") or fallback_answer("en")
    if target_language == "az":
        translated = await translate_to_azerbaijani(cleaned, provider=call_ollama)
        return clean_answer_text(translated) or cleaned
    return cleaned


async def generate_selected_item_answer(message: str, tool_result: ToolResult, metadata: LanguageIntent, plan: RoutePlan) -> tuple[str, bool]:
    evidence = to_json_text(_payload(tool_result))
    canonical_metadata = _metadata_with_answer_language(metadata, "en")
    try:
        answer = await asyncio.wait_for(
            _call_ollama_with_language_retry(
                build_item_answer_messages(message, evidence, canonical_metadata, f"{plan.task_type}:{plan.detail_level or 'normal'}", plan.target_reference),
                canonical_metadata,
            ),
            timeout=SELECTED_ANSWER_TIMEOUT_SECONDS,
        )
        answer = clean_language_boilerplate(clean_answer_text(answer), "en")
        if answer == fallback_answer("en") or is_bad_visible_answer(answer, "en") or _looks_like_full_critical_list(answer):
            return _ensure_structured_evidence_block(_deterministic_item_answer(tool_result, "en", plan.task_type), tool_result), False
        return _ensure_structured_evidence_block(_ensure_item_header(answer, tool_result, "en"), tool_result), True
    except (LLMError, TimeoutError, asyncio.TimeoutError):
        return _ensure_structured_evidence_block(_raw_evidence_fallback([tool_result], plan.task_type), tool_result), False


async def generate_answer(message: str, tool_results: list[ToolResult], conversation_history: list[dict], metadata: LanguageIntent) -> str:
    if not tool_results:
        return fallback_answer("en")
    if any(result.tool_name == "get_findings_by_severity" for result in tool_results) and "alert" in normalize_message(message):
        rendered = _render_critical_findings(tool_results, "en", planner_requested_limit(message) or 5)
        if rendered:
            return rendered
    builder = ContextBuilder()
    try:
        context = builder.build(tool_results, conversation_history, message)
        history = builder.history_text(conversation_history)
    except ContextTooLargeError as exc:
        raise CopilotError("Context is too large for the local model.", "CONTEXT_TOO_LARGE") from exc
    if not context.strip():
        return fallback_answer("en")
    try:
        canonical_metadata = _metadata_with_answer_language(metadata, "en")
        messages = build_answer_messages(message, context, history, canonical_metadata)
        return await _call_ollama_with_language_retry(messages, canonical_metadata)
    except LLMError:
        return _raw_evidence_fallback(tool_results)


async def generate_general_answer(message: str, conversation_history: list[dict], metadata: LanguageIntent) -> str:
    if metadata.intent == "capability_help" and is_azerbaijani_capability_question(message):
        return LANGUAGE_CAPABILITY_EN
    if is_explicit_azerbaijani_switch(message):
        return "I will answer in Azerbaijani."
    if is_explicit_english_switch(message):
        return "I will answer in English."
    builder = ContextBuilder()
    history = builder.minimal_history_text(conversation_history)
    canonical_metadata = _metadata_with_answer_language(metadata, "en")
    try:
        answer = await _call_ollama_with_language_retry(build_general_chat_messages(message, history, canonical_metadata), canonical_metadata)
    except LLMError:
        return MODEL_UNAVAILABLE_GENERAL
    return clean_language_boilerplate(clean_answer_text(answer), "en") or fallback_answer("en")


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


async def _execute_single_skill(skill_id: str, principal: Principal, session_state: dict | None, scan_id: str | None, target_language: str, params: dict | None = None) -> StepResult:
    """Execute a single skill and return its result."""
    start = time.perf_counter()
    params = params or {}
    skill = DSPM_SKILL_REGISTRY.get(skill_id)
    if not skill:
        return StepResult(skill_id=skill_id, answer="", error="unknown_skill")

    try:
        if skill_id == "sk_critical_findings_list":
            severity = "CRITICAL"
            limit = params.get("requested_limit", 5)
            result = await tools.get_findings_by_severity(principal, severity, limit=limit)
            result = role_filter(result, principal.role)
            payload = _payload(result)
            rendered = _render_critical_findings([result], target_language, limit)
            return StepResult(
                skill_id=skill_id, answer=rendered or fallback_answer(target_language),
                tool_results=[result], tools_used=["get_findings_by_severity"],
                sources=list(result.sources), elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_executive_dashboard":
            result = role_filter(await tools.get_executive_dashboard(principal), principal.role)
            payload = _payload(result)
            from backend.copilot.skill_renderers import render_executive_dashboard
            rendered = render_executive_dashboard(payload, target_language)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[result], tools_used=["get_executive_dashboard"],
                sources=list(result.sources), elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_severity_distribution":
            result = role_filter(await tools.get_severity_distribution(principal, scan_id), principal.role)
            payload = _payload(result)
            rendered = _render_severity_distribution(payload, target_language)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[result], tools_used=["get_severity_distribution"],
                sources=list(result.sources), elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_scan_comparison":
            result = role_filter(await tools.compare_scans(principal, 2), principal.role)
            payload = _payload(result)
            rendered = _render_scan_comparison(payload)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[result], tools_used=["compare_scans"],
                sources=list(result.sources), elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_finding_detail":
            resolved_item = params.get("resolved_item")
            identifier = None
            if resolved_item:
                identifier = resolved_item.get("full_detail_ref") or resolved_item.get("safe_identifier") or resolved_item.get("name")
            if not identifier:
                identifier = params.get("target_entity")
            if not identifier:
                return StepResult(skill_id=skill_id, answer=_clarification_answer("en"), elapsed_ms=int((time.perf_counter() - start) * 1000))
            result = role_filter(await tools.get_finding_detail(principal, str(identifier), scan_id), principal.role)
            payload = _payload(result)
            from backend.copilot.skill_renderers import render_finding_detail
            rendered = render_finding_detail(payload, target_language)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[result], tools_used=["get_finding_detail"],
                sources=list(result.sources), elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_report_generation":
            try:
                artifact = await asyncio.to_thread(create_report_artifact, principal, session_state, scan_id)
            except ArtifactError as exc:
                return StepResult(skill_id=skill_id, answer=f"Could not create report: {exc}", error="artifact_error", elapsed_ms=int((time.perf_counter() - start) * 1000))
            return StepResult(
                skill_id=skill_id, answer=_artifact_answer(artifact),
                elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_critical_filter":
            all_items = params.get("_all_previous_items") or []
            from backend.copilot.skill_renderers import render_critical_filter
            rendered = render_critical_filter(all_items, target_language)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[], tools_used=[],
                elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_sort_by_time":
            all_items = params.get("_all_previous_items") or []
            from backend.copilot.skill_renderers import render_sort_by_time
            rendered = render_sort_by_time(all_items, target_language)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[], tools_used=[],
                elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        if skill_id == "sk_teach_dspm":
            all_items = params.get("_all_previous_items") or []
            topic = params.get("topic")
            from backend.copilot.skill_renderers import render_teach_dspm
            rendered = render_teach_dspm(all_items, target_language, topic=topic)
            return StepResult(
                skill_id=skill_id, answer=rendered,
                tool_results=[], tools_used=[],
                elapsed_ms=int((time.perf_counter() - start) * 1000),
            )
        return StepResult(skill_id=skill_id, answer="", error="unimplemented_skill")
    except NoEvidenceError:
        return StepResult(skill_id=skill_id, answer=fallback_answer("en"), error="no_evidence", elapsed_ms=int((time.perf_counter() - start) * 1000))
    except Exception as exc:
        _log.warning("skill_execution_error skill=%s error=%s", skill_id, exc)
        return StepResult(skill_id=skill_id, answer=fallback_answer("en"), error=str(exc), elapsed_ms=int((time.perf_counter() - start) * 1000))


async def _execute_workflow(workflow: WorkflowPlan, principal: Principal, session_state: dict | None, scan_id: str | None, target_language: str) -> WorkflowResult:
    """Execute a multi-step workflow, chaining outputs between steps."""
    start = time.perf_counter()
    step_results: list[StepResult] = []

    for step in workflow.steps:
        params = resolve_step_dependency(step, step_results)
        result = await _execute_single_skill(step.skill_id, principal, session_state, scan_id, target_language, params)
        step_results.append(result)

    combined = combine_step_answers(step_results)
    total_llm = sum(1 for r in step_results if r.llm_called)
    elapsed = int((time.perf_counter() - start) * 1000)

    _log.info(
        "workflow_executed steps=%d llm_calls=%d elapsed_ms=%d skills=%s",
        len(step_results), total_llm, elapsed,
        [r.skill_id for r in step_results],
    )

    return WorkflowResult(
        steps=step_results,
        combined_answer=combined,
        total_elapsed_ms=elapsed,
        total_llm_calls=total_llm,
    )


async def handle_chat(message: str, principal: Principal, conversation_id: str | None, scan_id: str | None) -> ChatResponse:
    start = time.perf_counter()
    conv_id = conversation_id or memory.new_conversation_id()
    session_lock = await _get_session_lock(principal, conv_id)
    await session_lock.acquire()
    intent_value = "general"
    used_tools: list[str] = []
    sources: list[SourceRef] = []
    t_planner_done: float | None = None
    t_tools_done: float | None = None
    t_workflow_done: float | None = None
    t_provider_done: float | None = None
    t_translation_done: float | None = None
    t_rendering_done: float | None = None
    try:
        validate_input(message, principal)
        history = await memory.load_history(principal.tenant_id, conv_id)
        metadata = analyze_message(message)
        session_state = await load_session_context(principal, conv_id)
        target_language = _resolve_answer_language(message, metadata.language, session_state)
        canonical_metadata = _metadata_with_answer_language(metadata, "en")
        message_id = f"msg-{uuid.uuid4().hex[:16]}"
        canned_answer = get_canned_response(message, target_language, session_id=conv_id)
        if canned_answer:
            intent_value = metadata.intent if metadata.intent in {"small_talk", "capability_help", "complaint_or_misunderstanding"} else "small_talk"
            task_value = "complaint" if intent_value == "complaint_or_misunderstanding" else intent_value
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, canned_answer, [], [])
            await audit.log_interaction(
                principal, conv_id, len(message), intent_value, [], {}, len(canned_answer),
                int((time.perf_counter() - start) * 1000), 0, None, target_language,
                task_type=task_value,
                provider_planning_called=False,
                provider_final_called=False,
                final_answer_mode="canned_variant",
                provider_call_count=0,
                translator_called=False,
            )
            return ChatResponse(
                answer=canned_answer,
                intent=intent_value,
                task_type=task_value,
                language=target_language,
                sources=[],
                tools_used=[],
                conversation_id=conv_id,
                message_id=message_id,
                session_context_summary=_session_summary(next_session_state),
            )
        plan = await plan_request(message, session_state)
        t_planner_done = time.perf_counter()
        intent_value = plan.intent
        if plan.plan_fixup:
            fixup_payload = dict(plan.plan_fixup)
            fixup_payload.update({"conversation_id": conv_id, "message_id": message_id})
            await audit.log_plan_fixup(principal, fixup_payload)

        workflow = plan_workflow(message, plan.task_type, session_state)
        if workflow and workflow.is_compound:
            workflow_result = await _execute_workflow(workflow, principal, session_state, scan_id, target_language)
            workflow_tool_results = [tool_result for step in workflow_result.steps for tool_result in step.tool_results]
            canonical_answer = validate_output(workflow_result.combined_answer, principal, workflow_tool_results)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            used_tools = merge_tools_used(workflow_result.steps)
            sources = merge_sources(workflow_result.steps)
            next_session_state = build_context(principal, conv_id, intent_value, target_language, workflow_tool_results, answer)
            next_session_state = _merge_previous_list_context(next_session_state, session_state)
            next_session_state = _merge_language_lock(next_session_state, session_state)
            next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources if isinstance(source, SourceRef)])
            skill_names = [step.skill_id for step in workflow_result.steps]
            provider_call_count = (1 if workflow_result.total_llm_calls > 0 else 0)
            elapsed_ms_total = int((time.perf_counter() - start) * 1000)
            await audit.log_interaction(
                principal, conv_id, len(message), intent_value, used_tools, {}, len(answer),
                elapsed_ms_total, len(sources), None, target_language,
                task_type=plan.task_type,
                provider_planning_called=False,
                provider_final_called=workflow_result.total_llm_calls > 0,
                final_answer_mode="compound_workflow",
                provider_call_count=provider_call_count,
                translator_called=False,
                is_compound=True,
                workflow_step_count=len(workflow_result.steps),
                skill_names=skill_names,
                teaching_mode="sk_teach_dspm" in skill_names,
                teaching_topic="finding_remediation" if "sk_teach_dspm" in skill_names else None,
                tasks_dropped=[],
                elapsed_ms_total=elapsed_ms_total,
                elapsed_ms_workflow=workflow_result.total_elapsed_ms,
                elapsed_ms_rendering=int((time.perf_counter() - start) * 1000) - workflow_result.total_elapsed_ms if workflow_result.total_elapsed_ms else None,
            )
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[s for s in sources if isinstance(s, SourceRef)], tools_used=used_tools, conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if plan.task_type == "teaching":
            text = normalize_message(message)
            topic = "private_key" if "private key" in text or "private_key" in text else "secret"
            from backend.copilot.skill_renderers import render_teach_dspm
            canonical_answer = render_teach_dspm([], "en", topic=topic)
            answer = await _finalize_visible_answer(clean_answer_text(canonical_answer), target_language)
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            next_session_state["last_intent"] = "teaching"
            next_session_state["last_teaching_topic"] = topic
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], False, False, "teaching")
            await audit.log_interaction(
                principal, conv_id, len(message), intent_value, [], {}, len(answer),
                int((time.perf_counter() - start) * 1000), 0, None, target_language,
                task_type=plan.task_type,
                provider_planning_called=False,
                provider_final_called=False,
                final_answer_mode="teaching",
                provider_call_count=0,
                translator_called=target_language == "az",
                teaching_mode=True,
                teaching_topic=topic,
            )
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if _artifact_lookup_requested(message):
            artifact = (session_state or {}).get("latest_artifact") if isinstance(session_state, dict) else None
            canonical_answer = _artifact_answer(artifact) if isinstance(artifact, dict) else _no_artifact_answer()
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], False, False, "artifact_lookup")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, artifact=artifact if isinstance(artifact, dict) else None, session_context_summary=_session_summary(next_session_state))

        if plan.task_type in {"artifact_export", "report_generation", "report", "export"}:
            try:
                artifact = await asyncio.to_thread(create_report_artifact, principal, session_state, scan_id)
            except ArtifactError as exc:
                canonical_answer = f"I could not create a report artifact: {exc}"
                answer = await _finalize_visible_answer(canonical_answer, target_language)
                await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
                _trace_plan(conv_id, message, plan, [], False, False, "artifact_error")
                await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, "ARTIFACT_UNAVAILABLE", target_language)
                return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, error=None, session_context_summary=_session_summary(session_state))
            canonical_answer = _artifact_answer(artifact)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            next_session_state["latest_artifact"] = artifact
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], False, True, "artifact")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, artifact=artifact, session_context_summary=_session_summary(next_session_state))

        if plan.task_type == "language_switch":
            canonical_answer = await generate_general_answer(message, history, canonical_metadata)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], True, False, "llm_explanation")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if plan.task_type == "clarification":
            answer = _clarification_answer(target_language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], False, False, "fallback")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(session_state))

        if not plan.requires_evidence:
            canonical_answer = await generate_general_answer(message, history, canonical_metadata)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            next_session_state = _with_language_preference(session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
            _trace_plan(conv_id, message, plan, [], True, False, "llm_explanation")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if plan.task_type in FUNCTIONAL_TASKS:
            tool_result = await _functional_tool_result(principal, session_state, plan, scan_id)
            tool_results = [tool_result]
            used_tools = [tool_result.tool_name]
            sources = _sources(tool_results)
            canonical_answer = validate_output(_render_functional_answer(tool_result, plan.task_type), principal, tool_results)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
            next_session_state = build_context(principal, conv_id, intent_value, target_language, tool_results, answer)
            next_session_state = _merge_previous_list_context(next_session_state, session_state)
            next_session_state = _merge_language_lock(next_session_state, session_state)
            next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            _trace_plan(conv_id, message, plan, used_tools, False, True, "deterministic_functional")
            total_ms = int((time.perf_counter() - start) * 1000)
            await audit.log_interaction(
                principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results),
                len(answer), total_ms, len(sources), None, target_language,
                task_type=plan.task_type,
                provider_planning_called=False,
                provider_final_called=False,
                final_answer_mode="deterministic_functional",
                provider_call_count=0,
                translator_called=target_language == "az",
                elapsed_ms_total=total_ms,
                elapsed_ms_planner=int((t_planner_done - start) * 1000) if t_planner_done else None,
                elapsed_ms_tools=int((t_tools_done - start) * 1000) if t_tools_done else None,
            )
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=sources, tools_used=used_tools, conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if plan.task_type == "list_plus_remediation":
            severity_value = _severity_from_message(message) or "CRITICAL"
            limit = plan.requested_limit or 3
            try:
                tool_result = await tools.get_findings_by_severity(principal, severity_value, limit=limit)
                t_tools_done = time.perf_counter()
            except NoEvidenceError:
                return await _fallback_response(principal, conv_id, message, intent_value, used_tools, start)
            tool_results = [tool_result]
            used_tools = [tool_result.tool_name]
            sources = _sources(tool_results)
            payload = _payload(tool_result)
            items = (payload.get("results") or [])[:limit]
            if not items:
                canonical_answer = fallback_answer("en")
            else:
                from backend.copilot.skill_renderers import render_list_plus_remediation
                canonical_answer = render_list_plus_remediation(items, payload.get("scan_id"), target_language)
            canonical_answer = validate_output(canonical_answer, principal, tool_results)
            answer = clean_answer_text(canonical_answer) if target_language == "az" else await _finalize_visible_answer(canonical_answer, target_language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
            next_session_state = build_context(principal, conv_id, intent_value, target_language, tool_results, answer)
            next_session_state = _merge_language_lock(next_session_state, session_state)
            next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            _trace_plan(conv_id, message, plan, used_tools, False, True, "list_plus_remediation")
            total_ms = int((time.perf_counter() - start) * 1000)
            await audit.log_interaction(
                principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results),
                len(answer), total_ms, len(sources), None, target_language,
                task_type=plan.task_type,
                provider_planning_called=False,
                provider_final_called=False,
                final_answer_mode="list_plus_remediation",
                provider_call_count=0,
                translator_called=False,
                elapsed_ms_total=total_ms,
                elapsed_ms_planner=int((t_planner_done - start) * 1000) if t_planner_done else None,
                elapsed_ms_tools=int((t_tools_done - start) * 1000) if t_tools_done else None,
            )
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=sources, tools_used=used_tools, conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        if plan.task_type in SELECTED_ITEM_TASKS:
            if plan.task_type in REMEDIATION_TASKS:
                plural_items = _resolve_plan_items(session_state, plan, message)
                if len(plural_items) > 1:
                    from backend.copilot.skill_renderers import render_list_plus_remediation
                    limit = plan.requested_limit or len(plural_items)
                    scan_id = session_state.get("last_scan_id") if session_state else None
                    canonical_answer = render_list_plus_remediation(plural_items[:limit], scan_id, target_language)
                    canonical_answer = validate_output(canonical_answer, principal, [])
                    answer = clean_answer_text(canonical_answer) if target_language == "az" else await _finalize_visible_answer(canonical_answer, target_language)
                    await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
                    next_session_state = _merge_previous_list_context({}, session_state)
                    next_session_state = _merge_language_lock(next_session_state, session_state)
                    next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
                    await save_session_context(principal, conv_id, next_session_state)
                    _trace_plan(conv_id, message, plan, [], False, True, "plural_remediation_followup")
                    await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
                    return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))
            selected_item = _resolve_plan_item(session_state, plan)
            if not selected_item:
                answer = _clarification_answer(target_language)
                await memory.save_turn(principal.tenant_id, conv_id, message, answer, [], [])
                _trace_plan(conv_id, message, plan, [], False, False, "fallback")
                await audit.log_interaction(principal, conv_id, len(message), intent_value, [], {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
                return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=[], tools_used=[], conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(session_state))
            tool_result = await _selected_item_tool_result(principal, session_state, plan)
            tool_results = [tool_result]
            used_tools = [tool_result.tool_name]
            sources = _sources(tool_results)
            if target_language == "az":
                canonical_answer = _ensure_structured_evidence_block(_deterministic_item_answer(tool_result, "en", plan.task_type), tool_result)
                provider_final_called = False
            else:
                canonical_answer, provider_final_called = await generate_selected_item_answer(message, tool_result, canonical_metadata, plan)
            canonical_answer = validate_output(canonical_answer, principal, tool_results)
            answer = await _finalize_visible_answer(canonical_answer, target_language)
            await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
            next_session_state = build_context(principal, conv_id, intent_value, target_language, tool_results, answer)
            next_session_state = _merge_previous_list_context(next_session_state, session_state)
            next_session_state = _merge_language_lock(next_session_state, session_state)
            next_session_state["current_item"] = selected_item
            next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
            await save_session_context(principal, conv_id, next_session_state)
            _trace_plan(conv_id, message, plan, used_tools, provider_final_called, True, "llm_explanation" if provider_final_called else "fallback")
            await audit.log_interaction(principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results), len(answer), int((time.perf_counter() - start) * 1000), len(sources), None, target_language)
            return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=sources, tools_used=used_tools, conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))

        intent = _intent_for_plan(plan, message)
        intent_value = plan.intent or intent.intent
        tool_results = await execute_tools(intent, principal, message, scan_id, plan.requested_limit)
        t_tools_done = time.perf_counter()
        used_tools = [result.tool_name for result in tool_results]
        if plan.task_type in LIST_TASKS | CORRECTION_TASKS and any(result.tool_name == "get_findings_by_severity" for result in tool_results):
            canonical_answer = _render_critical_findings(tool_results, "en", plan.requested_limit or planner_requested_limit(message) or 5, repair=plan.task_type in CORRECTION_TASKS and metadata.intent == "complaint_or_misunderstanding")
            final_answer_mode = "deterministic_list"
            provider_final_called = False
            if not canonical_answer:
                canonical_answer = fallback_answer("en")
        else:
            canonical_answer = await generate_answer(message, tool_results, history, canonical_metadata)
            final_answer_mode = "hybrid" if plan.requires_llm_final_answer else "llm_explanation"
            provider_final_called = True
        canonical_answer = validate_output(canonical_answer, principal, tool_results)
        answer = await _finalize_visible_answer(canonical_answer, target_language)
        sources = _sources(tool_results)
        await memory.save_turn(principal.tenant_id, conv_id, message, answer, used_tools, [source.model_dump() for source in sources])
        next_session_state = build_context(principal, conv_id, intent_value, target_language, tool_results, answer)
        next_session_state = _merge_language_lock(next_session_state, session_state)
        next_session_state = _with_language_preference(next_session_state, principal, conv_id, target_language, message)
        await save_session_context(principal, conv_id, next_session_state)
        _trace_plan(conv_id, message, plan, used_tools, provider_final_called, True, final_answer_mode)
        total_ms = int((time.perf_counter() - start) * 1000)
        await audit.log_interaction(
            principal, conv_id, len(message), intent_value, used_tools, _tool_counts(tool_results),
            len(answer), total_ms, len(sources), None, target_language,
            task_type=plan.task_type,
            provider_planning_called=plan.provider_planning_called,
            provider_final_called=provider_final_called,
            final_answer_mode=final_answer_mode,
            provider_call_count=(1 if provider_final_called or plan.provider_planning_called else 0),
            translator_called=target_language == "az",
            elapsed_ms_total=total_ms,
            elapsed_ms_planner=int((t_planner_done - start) * 1000) if t_planner_done else None,
            elapsed_ms_tools=int((t_tools_done - start) * 1000) if t_tools_done else None,
        )
        return ChatResponse(answer=answer, intent=intent_value, task_type=plan.task_type, language=target_language, sources=sources, tools_used=used_tools, conversation_id=conv_id, message_id=message_id, session_context_summary=_session_summary(next_session_state))
    except NoEvidenceError:
        return await _fallback_response(principal, conv_id, message, intent_value, used_tools, start)
    except GuardrailError as exc:
        return await _error_response(principal, conv_id, message, intent_value, used_tools, start, "GUARDRAIL_BLOCKED", str(exc))
    except CopilotError as exc:
        return await _error_response(principal, conv_id, message, intent_value, used_tools, start, exc.error_code, exc.message)
    finally:
        session_lock.release()


async def _fallback_response(principal: Principal, conversation_id: str, message: str, intent: str, tools_used: list[str], start: float) -> ChatResponse:
    metadata = analyze_message(message)
    session_state = await load_session_context(principal, conversation_id)
    target_language = _resolve_answer_language(message, metadata.language, session_state)
    answer = await _finalize_visible_answer(fallback_answer("en"), target_language)
    next_session_state = _with_language_preference(session_state, principal, conversation_id, target_language, message)
    await save_session_context(principal, conversation_id, next_session_state)
    await audit.log_interaction(principal, conversation_id, len(message), intent, tools_used, {}, len(answer), int((time.perf_counter() - start) * 1000), 0, None, target_language)
    await memory.save_turn(principal.tenant_id, conversation_id, message, answer, tools_used, [])
    return ChatResponse(answer=answer, intent=intent, language=target_language, sources=[], tools_used=tools_used, conversation_id=conversation_id)


async def _error_response(principal: Principal, conversation_id: str, message: str, intent: str, tools_used: list[str], start: float, code: str, error_message: str) -> ChatResponse:
    metadata = analyze_message(message)
    session_state = await load_session_context(principal, conversation_id)
    target_language = _resolve_answer_language(message, metadata.language, session_state)
    await audit.log_interaction(principal, conversation_id, len(message), intent, tools_used, {}, 0, int((time.perf_counter() - start) * 1000), 0, code, target_language)
    return ChatResponse(answer=None, intent=intent, language=target_language, sources=[], tools_used=tools_used, conversation_id=conversation_id, error={"code": code, "message": error_message})


async def stream_chat(message: str, principal: Principal, conversation_id: str | None, scan_id: str | None) -> AsyncIterator[dict]:
    yield {"event": "status", "stage": "planning"}
    yield {"event": "status", "stage": "retrieving_evidence"}
    yield {"event": "status", "stage": "generating_answer"}
    response = await handle_chat(message, principal, conversation_id, scan_id)
    if response.error:
        yield {"event": "error", **response.error}
        return
    yield {"event": "token", "text": response.answer or ""}
    yield {
        "event": "done",
        "conversation_id": response.conversation_id,
        "intent": response.intent,
        "task_type": response.task_type,
        "message_id": response.message_id,
        "language": response.language,
        "sources": [source.model_dump() for source in response.sources],
        "tools_used": response.tools_used,
        "session_context_summary": response.session_context_summary,
    }
