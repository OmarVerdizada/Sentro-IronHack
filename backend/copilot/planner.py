from __future__ import annotations

import json
import asyncio
import os
import re
from dataclasses import dataclass
from typing import Any, Literal

from backend.copilot.language import LanguageIntent, analyze_message, normalize_message
from backend.copilot.llm_client import LLMError, call_ollama


TaskType = Literal[
    "critical_findings_list",
    "critical_finding_details",
    "critical_finding_remediation",
    "critical_finding_risk_explanation",
    "critical_finding_summary",
    "random_finding_risk",
    "scan_summary",
    "scan_comparison",
    "finding_history",
    "compliance_mapping",
    "severity_distribution",
    "remediation_status",
    "report_generation",
    "artifact_export",
    "follow_up_correction",
    "complaint_repair",
    "list",
    "details",
    "remediation",
    "explanation",
    "correction",
    "report",
    "export",
    "small_talk",
    "capability_help",
    "complaint",
    "language_switch",
    "clarification",
    "general",
    "list_plus_remediation",
    "teaching",
]


@dataclass(frozen=True)
class RoutePlan:
    language: str
    intent: str
    task_type: TaskType
    source: str
    target_entity: str | None
    target_reference: str | None
    target_index: int | None
    requested_limit: int | None
    detail_level: str | None
    requires_evidence: bool
    requires_llm_final_answer: bool
    requires_artifact: bool
    confidence: float
    reason: str
    provider_planning_called: bool
    provider_planning_succeeded: bool
    provider_error: str | None = None
    plan_fixup: dict[str, Any] | None = None


PLANNER_SYSTEM = (
    "/no_think\n\n"
    "You are the local planning layer for a DSPM AI Copilot. "
    "Return only compact valid JSON. Do not answer the user. "
    "Plan the request; tools will retrieve facts and the model may later explain them."
)

PLANNER_PROMPT = """Create a route plan for this DSPM Copilot message.

Allowed task_type values:
critical_findings_list, critical_finding_details, critical_finding_remediation,
critical_finding_risk_explanation, critical_finding_summary, scan_summary,
scan_comparison, finding_history, compliance_mapping, severity_distribution,
remediation_status, report_generation, artifact_export, follow_up_correction, complaint_repair,
small_talk, capability_help, complaint, language_switch, clarification, general.

Rules:
- Task precedence: export/report, scan comparison/history/remediation status/compliance/severity summary,
  remediation/recommendation, details/information/wide information, risk explanation, correction, then list.
- If the user asks compare/changed since previous scan/new findings since last scan, task_type=scan_comparison.
- If the user asks whether a finding is new/appeared before/recurring, task_type=finding_history.
- If the user asks whether something is fixed/still present/did we fix it yet, task_type=remediation_status.
- If the user asks GDPR/compliance/framework/regulatory impact, task_type=compliance_mapping.
- If the user asks high vs critical/severity distribution/risk summary counts, task_type=severity_distribution.
- If the user asks for a numbered critical alert/finding list, task_type=critical_findings_list.
- If the user asks for details/information/wide information about a filename/last/that/number N/3rd item,
  task_type=critical_finding_details.
- If the user asks what to do/recommend/remediate for last/that/number N, task_type=critical_finding_remediation.
- If the user asks why something is risky, task_type=critical_finding_risk_explanation.
- "last critical alert" after a previous list means target_reference=last_shown_critical_finding.
- "number 2" or "3rd one" means target_index=2 or 3.
- A filename such as release_secret_data_008.yaml means target_entity should be that filename
  and target_reference=explicit_filename.
- "wide information" means detail_level=wide.
- Critical alerts in this app are stored as critical findings/files unless evidence says otherwise.
- Do not invent counts or filenames.

Return JSON with these keys:
language, intent, task_type, source, target_entity, target_reference, target_index,
requested_limit, detail_level, requires_evidence, requires_llm_final_answer,
requires_artifact, confidence, reason.

Heuristic metadata:
{metadata}

Current session summary:
{session_summary}

User message:
{message}
"""

PLANNER_TIMEOUT = float(os.getenv("COPILOT_PLANNER_TIMEOUT", "2.5"))


_LIMIT_PATTERNS = [
    re.compile(r"\b(\d+)\s+eded\b", re.IGNORECASE),
    re.compile(r"\btop\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\blast\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\bgive\s+me\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\bshow\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\blist\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\b(\d+)\s+(?:critical|high|medium|low|kritik|tapinti|alert|finding)s?\b", re.IGNORECASE),
    re.compile(r"\bson\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\bilk\s+(\d+)\b", re.IGNORECASE),
]


def requested_limit(message: str, default: int | None = None) -> int | None:
    text = normalize_message(message)
    for pattern in _LIMIT_PATTERNS:
        match = pattern.search(text)
        if match:
            val = int(match.group(1))
            if 1 <= val <= 100:
                return val
    words = text.replace("-", " ").replace(".", " ").split()
    for word in words:
        if word.isdigit():
            return max(1, min(int(word), 25))
    return default


def _target_index(message: str) -> int | None:
    text = normalize_message(message)
    if any(term in text for term in ("last", "axirinci", "sonuncu")):
        return -1
    match = re.search(r"\b(?:number|no|#)\s*(\d{1,2})\b", text)
    if match:
        return max(1, min(int(match.group(1)), 25))
    match = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", text)
    if match:
        return max(1, min(int(match.group(1)), 25))
    if re.fullmatch(r"\d{1,2}", text):
        return max(1, min(int(text), 25))
    az_match = re.search(r"\b(\d{1,2})-(?:ci|cı|cu|cü)\b", text)
    if az_match:
        return max(1, min(int(az_match.group(1)), 25))
    ordinal_words = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
        "sixth": 6,
        "seventh": 7,
        "eighth": 8,
        "ninth": 9,
        "tenth": 10,
        "birinci": 1,
        "ikinci": 2,
        "ucuncu": 3,
        "dorduncu": 4,
        "besinci": 5,
    }
    for word, value in ordinal_words.items():
        if re.search(rf"\b{word}\b", text):
            return value
    return None


def _target_entity(message: str) -> str | None:
    match = re.search(r"\b([A-Za-z0-9_.-]+\.(?:ya?ml|json|txt|csv|env|pem|key|p12|pfx|xml|ini|conf|cfg|sql|py|js|ts|md))\b", message, re.IGNORECASE)
    return match.group(1) if match else None


def _has_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


_KNOWN_SIMPLE_MESSAGES = (
    "salam", "hi", "hello", "hey", "necesen", "netersen", "sag ol", "sagol", "tesekkur",
    "thanks", "thank you", "how are you", "how are u",
    "isleyirsan", "isleyirsen", "isleyir", "calisir", "calisirsan",
    "aktivsen", "aktivsən", "burdasan", "burda san", "ordasan",
    "are you working", "are you active", "are you there",
    "is it working", "do you work", "can you work",
    "is the copilot", "is the assistant",
    "test", "ok", "he", "hə", "yox",
    "neler ede bilirsen", "neler edebilersen", "neler edebilirsen",
    "ne ede bilirsen", "ne edebilersen", "ne edebilirsen",
    "what can you do", "what can u do", "help",
)

_RANDOM_FINDING_RISK_RE = re.compile(
    r"(random|təsadüfi|tesadufi|bir tapinti|bir finding|one finding|pick a|show me one|"
    r"random tapinti|random finding|random alert|random critical)"
    r".*"
    r"(niyə risklidir|niye risklidir|niyə təhlükəlidir|niye tehlikelidir|riskini izah|explain why|risk|why)",
    re.IGNORECASE,
)

_RANDOM_FINDING_RISK_REVERSE = re.compile(
    r"(niyə risklidir|niye risklidir|niyə təhlükəlidir|niye tehlikelidir|riskini izah|explain why|risk|why)"
    r".*"
    r"(random|təsadüfi|tesadufi|bir tapinti|bir finding|one finding|pick a|show me one|"
    r"random tapinti|random finding|random alert|random critical)",
    re.IGNORECASE,
)


def _session_summary(context: dict | None) -> dict:
    if not context:
        return {}
    return {
        "last_intent": context.get("last_intent"),
        "last_result_type": context.get("last_result_type"),
        "last_scan_id": context.get("last_scan_id"),
        "last_requested_limit": context.get("last_requested_limit"),
        "last_total_count": context.get("last_total_count"),
        "last_item": context.get("last_item"),
        "shown_count": len(context.get("last_shown_items") or []),
    }


def _reference_from_text(message: str, target_index: int | None) -> str | None:
    text = normalize_message(message)
    if target_index == -1:
        return "last_shown_critical_finding"
    if target_index:
        return "shown_item_index"
    if any(term in text for term in ("that one", "this one", "that alert", "that finding", "this finding", "that file", "bunu", "onu", "hemin", "this", "that", "it")):
        return "current_session_item"
    return None


_LIST_COUNT_SIGNALS = (
    "3 alert", "three alert", "four alert", "five alert", "last 3 critical", "last 3 alert",
    "give me last 3 critical", "give me 3 critical", "3 critical alert", "son 3 alert",
    "son 3 alerti", "son 5 alert", "3 kritik alert", "3 kritik tapinti",
    "son 5 kritik tapinti", "son 3 kritik alerti", "son 5 high finding",
    "not 1 alert", "not 1", "together", "birlikdə", "birlikde",
    "3 finding", "three finding", "4 alert", "5 alert",
)

_LIST_PLURAL_REMEDIATION_SIGNALS = (
    "and recommendation", "and recommendations", "with recommendation", "with recommendations",
    "ve recommendation", "və recommendation", "ve tavsiyye", "və tövsiyə",
    "ve remediation", "və remediation", "and remediation",
)

_REMEDIATION_SIGNALS = (
    "recommend", "recommendation", "remediate", "remediation",
    "what can i do", "what should i do", "what u recommend", "what do you recommend",
    "nələr etməliyəm", "neler etmeliyem", "nə etməliyəm", "ne etmeliyem",
    "tövsiyə", "tövsiyem", "düzəliş", "həll", "fix", "remediation",
)

_PLURAL_ALL_SIGNALS = (
    "all of them", "all items", "all findings", "all three", "all four", "all five",
    "hamısı", "hamısına", "bunların", "bunlar üçün", "bu 3 alert",
    "bu 3 tapıntı", "bu üç", "for all", "each of them",
)


def _is_list_plus_remediation_compound(text: str, limit: int | None) -> bool:
    if limit is not None and limit >= 2:
        has_remediation = _has_any(text, _REMEDIATION_SIGNALS)
        has_explicit_count = _has_any(text, _LIST_COUNT_SIGNALS)
        if has_remediation and has_explicit_count:
            return True
    if _has_any(text, _LIST_PLURAL_REMEDIATION_SIGNALS):
        return True
    if limit is not None and limit >= 2 and _has_any(text, _PLURAL_ALL_SIGNALS):
        return True
    return False


def heuristic_plan(message: str, metadata: LanguageIntent, context: dict | None, provider_error: str | None = None) -> RoutePlan:
    text = normalize_message(message)
    limit = requested_limit(message)
    index = _target_index(message)
    entity = _target_entity(message)
    reference = _reference_from_text(message, index)
    has_previous_list = bool((context or {}).get("last_shown_items"))
    has_current_item = bool((context or {}).get("current_item"))
    detail_level = "wide" if _has_any(text, ("wide information", "detailed information", "deep information", "full information", "genis melumat", "geniş məlumat")) else None
    is_details_request = _has_any(text, ("detail", "details", "information", "info", "wide information", "about", "show me", "show the", "tell me about", "melumat", "haqqinda", "genis melumat"))
    is_risk_request = _has_any(text, ("why", "risky", "riskli", "niye", "niyə"))
    is_remediation_request = _has_any(text, ("recommend", "remediation", "remediate", "what should i do", "what u recommend", "what do you recommend", "indi ne etmeliyem"))
    is_comparison_request = _has_any(text, ("compare", "comparison", "changed since", "what changed", "previous scan", "last 2 scans", "last two scans", "since last scan", "new critical findings"))
    is_history_request = _has_any(text, ("is this a new finding", "is this new", "appeared before", "appeared previously", "recurring", "seen before", "new finding"))
    is_remediation_status_request = _has_any(text, ("did we fix", "is this fixed", "still present", "fixed yet", "is it fixed"))
    is_compliance_request = _has_any(text, ("gdpr", "compliance", "framework", "regulatory", "pci", "iso 27001", "soc 2", "violate"))
    is_severity_distribution_request = _has_any(text, ("high vs critical", "critical vs high", "severity distribution", "risk summary", "how many high", "how many critical"))
    is_random_finding_risk = bool(_RANDOM_FINDING_RISK_RE.search(message) or _RANDOM_FINDING_RISK_REVERSE.search(message))
    is_teaching_request = _has_any(text, (
        "teach", "teach me", "step by step", "how to fix", "what does this mean",
        "oyret", "oyredici", "addim addim", "basa sal", "sade dille",
        "ne demekdir", "nece duzeltmek", "nece duzeltmeliyem", "nece edim",
    ))

    if any(phrase in text for phrase in (
        "ingilis dilinde danisaq", "english dilinde danisaq", "switch to english",
        "lets speak english", "let us speak english", "speak english", "respond in english",
        "in english please", "use english", "ingilis dilinde", "ingilis dilinde danis",
        "azerbaycan dilinde danis", "azerbaycanca cavab ver", "respond in azerbaijani",
        "use azerbaijani", "answer in azerbaijani", "switch to azerbaijani",
        "lets speak azerbaijani", "respond in",
    )):
        task: TaskType = "language_switch"
        intent = "language_switch"
        requires_evidence = False
        requires_final = False
        source = "none"
    elif metadata.intent == "small_talk":
        task = "small_talk"
        intent = "small_talk"
        requires_evidence = False
        requires_final = True
        source = "none"
    elif metadata.intent == "capability_help":
        task = "capability_help"
        intent = "capability_help"
        requires_evidence = False
        requires_final = True
        source = "none"
    elif metadata.intent == "complaint_or_misunderstanding":
        task = "complaint" if not has_previous_list else "complaint_repair"
        intent = "complaint_or_misunderstanding" if task == "complaint" else "critical_findings"
        requires_evidence = task == "complaint_repair"
        requires_final = task == "complaint"
        source = "current_session" if has_previous_list else "none"
    elif is_random_finding_risk:
        task = "random_finding_risk"
        intent = "finding_search"
        requires_evidence = True
        requires_final = True
        source = "latest_scan"
        limit = 1
    elif (
        is_teaching_request
        and limit is None
        and not any(term in text for term in ("critical", "kritik", "alert", "alerts"))
        and any(term in text for term in ("private key", "private_key", "jwt", "secret", "api key", "api_key", "tapinti", "finding"))
    ):
        task = "teaching"
        intent = "teaching"
        requires_evidence = False
        requires_final = False
        source = "none"
    elif metadata.intent == "report_export" or "pdf" in text or "export" in text or "report" in text:
        task = "artifact_export" if "export" in text or "pdf" in text else "report_generation"
        intent = "report_export"
        requires_evidence = True
        requires_final = True
        source = "current_session" if has_previous_list else "latest_scan"
    elif is_comparison_request:
        task = "scan_comparison"
        intent = "scan_comparison"
        requires_evidence = True
        requires_final = False
        source = "scan_history"
        limit = limit or 2
    elif is_remediation_status_request:
        task = "remediation_status"
        intent = "remediation_status"
        requires_evidence = True
        requires_final = False
        source = "latest_scan_or_session"
        reference = "explicit_filename" if entity else reference or ("last_shown_critical_finding" if "last" in text else "current_session_item")
        index = index if index is not None else (-1 if "last" in text else None)
        limit = None
    elif is_history_request:
        task = "finding_history"
        intent = "finding_history"
        requires_evidence = True
        requires_final = False
        source = "latest_scan_or_session"
        reference = "explicit_filename" if entity else reference or ("last_shown_critical_finding" if "last" in text else "current_session_item")
        index = index if index is not None else (-1 if "last" in text else None)
        limit = None
    elif is_compliance_request:
        task = "compliance_mapping"
        intent = "compliance_mapping"
        requires_evidence = True
        requires_final = False
        source = "latest_scan_or_session"
        reference = "explicit_filename" if entity else reference or ("last_shown_critical_finding" if "last" in text else "current_session_item")
        index = index if index is not None else (-1 if "last" in text else None)
        limit = None
    elif is_severity_distribution_request:
        task = "severity_distribution"
        intent = "severity_distribution"
        requires_evidence = True
        requires_final = False
        source = "latest_scan"
    elif _is_list_plus_remediation_compound(text, limit):
        task = "list_plus_remediation"
        intent = "critical_findings"
        requires_evidence = True
        requires_final = False
        source = "latest_scan"
    elif is_remediation_request:
        if has_previous_list or reference or entity:
            task = "critical_finding_remediation"
            intent = "critical_finding_remediation"
            requires_evidence = True
            requires_final = True
            source = "current_session" if has_previous_list and not entity else "latest_scan_or_session"
            reference = "explicit_filename" if entity else reference or ("last_shown_critical_finding" if "last" in text else "current_session_item" if has_current_item else "last_shown_critical_finding")
            index = index if index is not None else (-1 if reference == "last_shown_critical_finding" else None)
            limit = None
        elif any(term in text for term in ("remediation", "remediate", "recommend")):
            task = "remediation"
            intent = "remediation_advice"
            requires_evidence = True
            requires_final = True
            source = "latest_scan"
        else:
            task = "clarification"
            intent = "follow_up"
            requires_evidence = False
            requires_final = False
            source = "none"
    elif is_details_request and (entity or has_previous_list or reference or "one" in text or "number" in text or "last critical alert" in text):
        task = "critical_finding_details"
        intent = "critical_finding_details"
        requires_evidence = True
        requires_final = True
        source = "current_session" if has_previous_list and not entity else "latest_scan_or_session"
        reference = "explicit_filename" if entity else reference or ("last_shown_critical_finding" if "last" in text else "current_session_item")
        index = index if index is not None else (-1 if "last" in text else None)
        limit = None
    elif is_risk_request and (has_previous_list or reference or entity or "number" in text):
        task = "critical_finding_risk_explanation"
        intent = "critical_finding_explanation"
        requires_evidence = True
        requires_final = True
        source = "current_session" if has_previous_list and not entity else "latest_scan_or_session"
        reference = "explicit_filename" if entity else reference or "current_session_item"
        limit = None
    elif (limit is not None and has_previous_list and any(term in text for term in ("not", "dedim", "yox"))) or (limit is not None and re.fullmatch(r"\d{1,2}", text) and has_previous_list):
        task = "follow_up_correction"
        intent = "critical_findings"
        requires_evidence = True
        requires_final = False
        source = "latest_scan"
    elif any(term in text for term in ("critical alert", "critical alerts", "critical finding", "critical findings", "kritik tapinti", "kritik tapintilar", "alertleri", "alertlerin")):
        task = "critical_findings_list"
        intent = "critical_findings"
        requires_evidence = True
        requires_final = False
        source = "latest_scan"
        limit = limit or 5
        reference = None
        index = None
    elif _has_any(text, ("scan summary", "latest scan", "son skan", "skan xulasesi", "scan netice", "scan xulase", "scan report", "executive summary", "dashboard summary")):
        task = "scan_summary"
        intent = "executive_summary"
        requires_evidence = True
        requires_final = True
        source = "latest_scan"
    elif metadata.should_use_dspm_tools:
        task = "general"
        intent = metadata.intent
        requires_evidence = True
        requires_final = True
        source = "latest_scan"
    else:
        task = "general" if metadata.intent == "unclear" else metadata.intent  # type: ignore[assignment]
        intent = metadata.intent
        requires_evidence = False
        requires_final = True
        source = "none"

    return RoutePlan(
        language=metadata.language,
        intent=intent,
        task_type=task,
        source=source,
        target_entity=entity,
        target_reference=reference,
        target_index=index,
        requested_limit=limit,
        detail_level=detail_level,
        requires_evidence=requires_evidence,
        requires_llm_final_answer=requires_final,
        requires_artifact=task in {"report", "export"},
        confidence=0.72 if provider_error else 0.86,
        reason="Heuristic fallback route plan." if provider_error else "Heuristic route plan.",
        provider_planning_called=bool(provider_error),
        provider_planning_succeeded=False,
        provider_error=provider_error,
    )


def _coerce_plan(data: dict[str, Any], metadata: LanguageIntent, fallback: RoutePlan) -> RoutePlan:
    original_task = str(data.get("task_type") or fallback.task_type)
    task = original_task
    allowed = set(TaskType.__args__)  # type: ignore[attr-defined]
    if task not in allowed:
        task = fallback.task_type
    index = data.get("target_index", fallback.target_index)
    try:
        index = int(index) if index is not None else None
    except (TypeError, ValueError):
        index = fallback.target_index
    limit = data.get("requested_limit", fallback.requested_limit)
    try:
        limit = max(1, min(int(limit), 25)) if limit is not None else None
    except (TypeError, ValueError):
        limit = fallback.requested_limit
    source = str(data.get("source") or fallback.source)
    target_entity = data.get("target_entity") or fallback.target_entity
    target_reference = data.get("target_reference") or fallback.target_reference
    detail_level = data.get("detail_level") or fallback.detail_level
    requires_evidence = bool(data.get("requires_evidence", fallback.requires_evidence))
    requires_llm_final_answer = bool(data.get("requires_llm_final_answer", fallback.requires_llm_final_answer))
    requires_artifact = bool(data.get("requires_artifact", fallback.requires_artifact))
    if source == "current_session" and fallback.source != "current_session" and not fallback.target_reference:
        source = fallback.source
        target_reference = fallback.target_reference
        task = fallback.task_type
    deterministic_dspm_tasks = {
        "critical_findings_list",
        "critical_finding_details",
        "critical_finding_remediation",
        "critical_finding_risk_explanation",
        "report_generation",
        "artifact_export",
        "follow_up_correction",
        "complaint_repair",
        "scan_comparison",
        "finding_history",
        "compliance_mapping",
        "severity_distribution",
        "remediation_status",
        "list_plus_remediation",
    }
    if fallback.task_type in deterministic_dspm_tasks:
        task = fallback.task_type
        source = fallback.source
        target_entity = fallback.target_entity or target_entity
        target_reference = fallback.target_reference or target_reference
        index = fallback.target_index
        limit = fallback.requested_limit
        detail_level = fallback.detail_level
        requires_evidence = fallback.requires_evidence
        requires_llm_final_answer = fallback.requires_llm_final_answer
        requires_artifact = fallback.requires_artifact
    plan_fixup = None
    if task != original_task:
        plan_fixup = {
            "original_llm_task_type": original_task,
            "fixed_task_type": task,
            "trigger": fallback.reason,
            "target_entity": fallback.target_entity or target_entity,
        }
    return RoutePlan(
        language=str(data.get("language") or metadata.language),
        intent=str(data.get("intent") or fallback.intent),
        task_type=task,  # type: ignore[arg-type]
        source=source,
        target_entity=str(target_entity) if target_entity else None,
        target_reference=target_reference,
        target_index=index,
        requested_limit=limit,
        detail_level=str(detail_level) if detail_level else None,
        requires_evidence=requires_evidence,
        requires_llm_final_answer=requires_llm_final_answer,
        requires_artifact=requires_artifact,
        confidence=float(data.get("confidence") or fallback.confidence),
        reason=str(data.get("reason") or "Provider route plan."),
        provider_planning_called=True,
        provider_planning_succeeded=True,
        provider_error=None,
        plan_fixup=plan_fixup,
    )


_HEURISTIC_TRUSTED_TASKS: set[str] = {
    "critical_findings_list",
    "critical_finding_details",
    "critical_finding_remediation",
    "critical_finding_risk_explanation",
    "critical_finding_summary",
    "random_finding_risk",
    "scan_summary",
    "scan_comparison",
    "finding_history",
    "compliance_mapping",
    "severity_distribution",
    "remediation_status",
    "report_generation",
    "artifact_export",
    "follow_up_correction",
    "complaint_repair",
    "list",
    "details",
    "remediation",
    "explanation",
    "correction",
    "report",
    "export",
    "small_talk",
    "capability_help",
    "complaint",
    "language_switch",
    "list_plus_remediation",
    "teaching",
}


async def plan_request(message: str, session_context: dict | None = None) -> RoutePlan:
    metadata = analyze_message(message)
    fallback = heuristic_plan(message, metadata, session_context)
    if fallback.task_type in _HEURISTIC_TRUSTED_TASKS:
        return fallback
    if metadata.intent in {"small_talk", "capability_help", "complaint_or_misunderstanding"}:
        return fallback
    text = normalize_message(message)
    if any(phrase in text for phrase in _KNOWN_SIMPLE_MESSAGES):
        return fallback
    if _RANDOM_FINDING_RISK_RE.search(message) or _RANDOM_FINDING_RISK_REVERSE.search(message):
        return fallback
    prompt = PLANNER_PROMPT.format(
        metadata=json.dumps(metadata.model_dump(), ensure_ascii=False, default=str),
        session_summary=json.dumps(_session_summary(session_context), ensure_ascii=False, default=str),
        message=message,
    )
    try:
        raw = await asyncio.wait_for(
            call_ollama([{"role": "system", "content": PLANNER_SYSTEM}, {"role": "user", "content": prompt}], json_mode=True),
            timeout=PLANNER_TIMEOUT,
        )
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("planner JSON was not an object")
        return _coerce_plan(data, metadata, fallback)
    except (LLMError, TimeoutError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return heuristic_plan(message, metadata, session_context, provider_error=type(exc).__name__)
