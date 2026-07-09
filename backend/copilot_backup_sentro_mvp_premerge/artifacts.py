from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.copilot.session_context import sanitize_text
from backend.security import Principal
from backend.store import DATA_DIR, read_scan_report


ARTIFACT_ID_RE = re.compile(r"^[a-f0-9]{32}$")
ARTIFACT_ROOT = DATA_DIR / "copilot"


class ArtifactError(Exception):
    """Raised when a Copilot artifact cannot be created or served safely."""


def _safe(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isalnum() or ch in {"-", "_"})[:80] or "default"


def _artifact_dir(principal: Principal) -> Path:
    return ARTIFACT_ROOT / _safe(principal.tenant_id) / "artifacts" / _safe(principal.subject)


def _escape_pdf_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(text: str, width: int = 92) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines() or [""]:
        current = ""
        for word in raw.split():
            candidate = f"{current} {word}".strip()
            if len(candidate) > width and current:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines


def _write_simple_pdf(path: Path, title: str, body: str) -> None:
    lines = _wrap_lines(f"{title}\n\n{body}")[:90]
    commands = ["BT", "/F1 10 Tf", "50 780 Td", "14 TL"]
    for index, line in enumerate(lines):
        if index:
            commands.append("T*")
        encoded = _escape_pdf_text(line).encode("latin-1", "replace").decode("latin-1")
        commands.append(f"({encoded}) Tj")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    payload = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{number} 0 obj\n".encode("ascii"))
        payload.extend(obj)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    payload.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(payload))


def _report_body(report: dict, session_context: dict | None) -> str:
    summary = report.get("summary") or {}
    scan_id = report.get("scan_id") or "latest"
    lines = [
        f"Scan ID: {scan_id}",
        f"Timestamp: {sanitize_text(report.get('timestamp'))}",
        f"Source: {sanitize_text(report.get('source'))}",
        "",
        "Scan summary:",
        f"- Total files: {summary.get('total_files', 0)}",
        f"- Critical: {summary.get('critical', 0)}",
        f"- High: {summary.get('high', 0)}",
        f"- Medium: {summary.get('medium', 0)}",
        f"- Low: {summary.get('low', 0)}",
    ]
    shown_items = (session_context or {}).get("last_shown_items") or []
    if shown_items:
        lines.extend(["", "Last shown critical findings:"])
        for item in shown_items[:10]:
            lines.append(
                f"{item.get('index')}. {sanitize_text(item.get('name'), 160)} - "
                f"severity {sanitize_text(item.get('severity'), 40)}, risk score {item.get('risk_score')}"
            )
    current_item = (session_context or {}).get("current_item") or (session_context or {}).get("last_item")
    if isinstance(current_item, dict) and current_item.get("name"):
        lines.extend(["", "Current selected finding:", f"- {sanitize_text(current_item.get('name'), 160)}"])
    actions = (session_context or {}).get("last_recommended_actions") or []
    if actions:
        lines.extend(["", "Recommended actions:"])
        for action in actions[:8]:
            lines.append(f"- {sanitize_text(action, 180)}")
    return "\n".join(lines).strip()


def _render_html(title: str, body: str) -> str:
    escaped = html.escape(body)
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font-family:Arial,sans-serif;margin:32px;line-height:1.45}"
        "pre{white-space:pre-wrap}</style></head><body>"
        f"<h1>{html.escape(title)}</h1><pre>{escaped}</pre></body></html>"
    )


def create_report_artifact(principal: Principal, session_context: dict | None, scan_id: str | None = None) -> dict:
    report = read_scan_report(principal.tenant_id, scan_id)
    if not report:
        raise ArtifactError("No DSPM scan report is available to export.")
    artifact_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    source_scan_id = str(report.get("scan_id") or scan_id or "latest")
    filename = f"dspm_report_{source_scan_id}.pdf"
    safe_filename = re.sub(r"[^A-Za-z0-9_.-]", "_", filename)
    root = _artifact_dir(principal)
    root.mkdir(parents=True, exist_ok=True)
    pdf_path = root / f"{artifact_id}.pdf"
    html_path = root / f"{artifact_id}.html"
    metadata_path = root / f"{artifact_id}.json"
    title = "DSPM Copilot Report"
    body = _report_body(report, session_context)
    html_path.write_text(_render_html(title, body), encoding="utf-8")
    _write_simple_pdf(pdf_path, title, body)
    metadata = {
        "artifact_id": artifact_id,
        "type": "pdf",
        "filename": safe_filename,
        "download_url": f"/api/v1/copilot/artifacts/{artifact_id}",
        "created_at": created_at,
        "source_scan_id": source_scan_id,
        "media_type": "application/pdf",
        "storage_filename": pdf_path.name,
        "html_storage_filename": html_path.name,
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return {key: value for key, value in metadata.items() if key not in {"storage_filename", "html_storage_filename", "media_type"}}


def load_artifact_metadata(principal: Principal, artifact_id: str) -> dict | None:
    if not ARTIFACT_ID_RE.fullmatch(artifact_id or ""):
        return None
    metadata_path = _artifact_dir(principal) / f"{artifact_id}.json"
    try:
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if data.get("artifact_id") != artifact_id:
        return None
    return data


def artifact_file(principal: Principal, artifact_id: str) -> tuple[Path, dict] | None:
    metadata = load_artifact_metadata(principal, artifact_id)
    if not metadata:
        return None
    filename = str(metadata.get("storage_filename") or "")
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:pdf|html)", filename):
        return None
    path = (_artifact_dir(principal) / filename).resolve()
    root = _artifact_dir(principal).resolve()
    if not path.is_file() or root not in path.parents:
        return None
    return path, metadata
