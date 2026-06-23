from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from backend.copilot.schemas import SourceRef, ToolResult
from backend.security import Principal
from backend.store import DATA_DIR


MAX_ENTITY_ITEMS = 8
MAX_SUMMARY_CHARS = 500
CONTEXT_VERSION = 1
WINDOWS_PATH_RE = re.compile(r'\b[A-Za-z]:\\(?:[^\\/:*?"<>|\r\n]+\\)*[^\\/:*?"<>|\r\n,.;)]*')
UNIX_PATH_RE = re.compile(r"(?<!\w)/(?:Users|home|mnt|var|tmp|etc|opt|root)/[^\s,.;)]*")
CREDENTIAL_RE = re.compile(r"\b(password|api_key|apikey|secret|token|private_key)=\S+", re.IGNORECASE)


def _safe(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isalnum() or ch in {"-", "_"})[:80] or "default"


def _context_path(principal: Principal, conversation_id: str) -> Path:
    return (
        DATA_DIR
        / "copilot"
        / _safe(principal.tenant_id)
        / "session_context"
        / f"{_safe(principal.subject)}_{_safe(conversation_id)}.json"
    )


def _display_name(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).replace("\\", "/").rstrip("/")
    name = PurePosixPath(text).name
    return (name or text)[:160]


def sanitize_text(value: Any, limit: int = MAX_SUMMARY_CHARS) -> str:
    text = str(value or "")
    text = WINDOWS_PATH_RE.sub(lambda match: _display_name(match.group(0)) or "[local file]", text)
    text = UNIX_PATH_RE.sub(lambda match: _display_name(match.group(0)) or "[local file]", text)
    text = CREDENTIAL_RE.sub(lambda match: f"{match.group(1)}=[REDACTED]", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _load_json_content(result: ToolResult) -> dict:
    try:
        data = json.loads(result.content)
    except json.JSONDecodeError:
        return {"summary": sanitize_text(result.content)}
    return data if isinstance(data, dict) else {"value": data}


def _first_scan_id(payloads: list[dict], sources: list[SourceRef]) -> str | None:
    for payload in payloads:
        scan_id = payload.get("scan_id")
        if scan_id:
            return str(scan_id)
        nested = payload.get("findings_context")
        if isinstance(nested, dict) and nested.get("scan_id"):
            return str(nested.get("scan_id"))
    for source in sources:
        if source.scan_id:
            return source.scan_id
    return None


def _append_unique(items: list[str], value: Any) -> None:
    text = _display_name(value)
    if text and text not in items and len(items) < MAX_ENTITY_ITEMS:
        items.append(text)


def _extract_entities(payloads: list[dict], sources: list[SourceRef]) -> dict[str, list[str]]:
    entities: dict[str, list[str]] = {"files": [], "assets": [], "findings": [], "alerts": []}
    for source in sources:
        if source.type == "alert":
            _append_unique(entities["alerts"], source.severity or source.scan_id)
        elif source.type == "finding":
            _append_unique(entities["files"], source.path)
            _append_unique(entities["findings"], source.severity)
    for payload in payloads:
        for key in ("results", "top_assets", "top_risks", "top_findings"):
            for item in payload.get(key) or []:
                if isinstance(item, dict):
                    _append_unique(entities["files"], item.get("name") or item.get("path"))
                    _append_unique(entities["assets"], item.get("name") or item.get("path"))
                    _append_unique(entities["findings"], item.get("severity"))
        for item in payload.get("alerts") or []:
            if isinstance(item, dict):
                _append_unique(entities["alerts"], item.get("title") or item.get("severity") or item.get("scan_id"))
        for item in payload.get("remediation_summary") or []:
            if isinstance(item, dict):
                _append_unique(entities["files"], item.get("path"))
                _append_unique(entities["findings"], item.get("severity"))
        nested = payload.get("findings_context")
        if isinstance(nested, dict):
            nested_entities = _extract_entities([nested], sources)
            for key, values in nested_entities.items():
                for value in values:
                    _append_unique(entities[key], value)
    return entities


def _extract_actions(payloads: list[dict]) -> list[str]:
    actions: list[str] = []
    for payload in payloads:
        for item in payload.get("remediation_summary") or []:
            if isinstance(item, dict):
                for action in item.get("actions") or []:
                    _append_unique(actions, sanitize_text(action, 160))
        for key in ("results", "top_assets", "top_risks", "top_findings"):
            for item in payload.get(key) or []:
                if isinstance(item, dict):
                    remediation = item.get("remediation") or {}
                    for action in remediation.get("actions") or []:
                        _append_unique(actions, sanitize_text(action, 160))
    return actions[:MAX_ENTITY_ITEMS]


def _session_intent(intent: str, tool_names: list[str]) -> str:
    if "get_recent_alerts" in tool_names or intent == "alert_summary":
        return "critical_alerts"
    if "generate_remediation_summary" in tool_names or intent == "remediation_advice":
        return "remediation"
    if "get_high_risk_assets" in tool_names or intent == "asset_risk":
        return "high_risk_assets"
    if "get_scan_history" in tool_names or intent == "executive_summary":
        return "latest_scan"
    return intent or "unknown"


def build_context(
    principal: Principal,
    conversation_id: str,
    intent: str,
    language: str,
    tool_results: list[ToolResult],
    answer: str,
) -> dict:
    payloads = [_load_json_content(result) for result in tool_results]
    sources = [source for result in tool_results for source in result.sources]
    tool_names = [result.tool_name for result in tool_results]
    entities = _extract_entities(payloads, sources)
    source_count = sum(len(result.sources) for result in tool_results)
    summary_parts = [f"{len(tool_results)} tool result(s)", f"{source_count} source(s)"]
    scan_id = _first_scan_id(payloads, sources)
    if scan_id:
        summary_parts.append(f"scan_id={scan_id}")
    return {
        "version": CONTEXT_VERSION,
        "conversation_id": conversation_id,
        "tenant_id": principal.tenant_id,
        "user_id": principal.subject,
        "last_intent": _session_intent(intent, tool_names),
        "last_language": language if language in {"en", "az"} else "en",
        "last_scan_id": scan_id,
        "last_time_range": None,
        "last_entities": entities,
        "last_tool_names": tool_names,
        "last_tool_result_summary": sanitize_text("; ".join(summary_parts)),
        "last_answer_summary": sanitize_text(answer),
        "last_recommended_actions": _extract_actions(payloads),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def save_session_context(principal: Principal, conversation_id: str, context: dict) -> None:
    path = _context_path(principal, conversation_id)

    def write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(context, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    await asyncio.to_thread(write)


async def load_session_context(principal: Principal, conversation_id: str) -> dict | None:
    path = _context_path(principal, conversation_id)

    def read() -> dict | None:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("tenant_id") != principal.tenant_id or data.get("user_id") != principal.subject:
            return None
        return data

    try:
        return await asyncio.to_thread(read)
    except (OSError, json.JSONDecodeError):
        return None
