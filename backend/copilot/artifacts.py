from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.copilot.report_model import build_report_model
from backend.copilot.session_context import sanitize_text
from backend.security import Principal, create_artifact_download_token
from backend.store import DATA_DIR, read_scan_history, read_scan_report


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


# Azerbaijani/Latin-extended characters that cannot be represented in Latin-1.
# Transliterate to ASCII equivalents before encoding to avoid silent '?' replacement.
_AZ_TO_ASCII: dict[str, str] = {
    "ə": "e", "Ə": "E",
    "ı": "i", "İ": "I",
    "ğ": "g", "Ğ": "G",
    "ş": "s", "Ş": "S",
    "ç": "c", "Ç": "C",
    "ö": "o", "Ö": "O",
    "ü": "u", "Ü": "U",
}


def _transliterate_for_pdf(text: str) -> str:
    """Replace extended Latin characters that Latin-1 cannot encode.

    This prevents silent ``?`` corruption for Azerbaijani text in generated PDFs.
    """
    for char, replacement in _AZ_TO_ASCII.items():
        text = text.replace(char, replacement)
    return text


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


# NOTE (styled PDF): this writes a minimal, hand-built plain-text PDF. The
# dashboard's rich "PDF Composer" (severity boxes, donut/bar charts, remediation
# cards, evidence tables) is rendered entirely client-side in frontend/app.js
# (buildExecutiveReportHtml + exportPdf via window.print) — there is no
# server-side HTML->PDF renderer, and none of weasyprint / pdfkit / reportlab is
# installed. Producing the same styled output server-side would require adding
# such a dependency (explicitly out of scope). The closest already-available
# styled artifact is the Composer-aligned HTML written by _render_report_html
# below and served via `html_download_url`; the styled *PDF* is intentionally
# not generated here.
def _write_simple_pdf(path: Path, title: str, body: str, truncated: bool = False) -> dict:
    all_lines = _wrap_lines(f"{title}\n\n{body}")
    original_count = len(all_lines)
    will_truncate = original_count > 90
    lines = all_lines[:90]
    included_count = len(lines)
    if will_truncate:
        notice = f"[Report truncated. Full content available in HTML version. Original: {original_count} lines, included: {included_count} lines.]"
        if lines:
            lines[-1] = notice
        else:
            lines.append(notice)
    commands = ["BT", "/F1 10 Tf", "50 780 Td", "14 TL"]
    for index, line in enumerate(lines):
        if index:
            commands.append("T*")
        transliterated = _transliterate_for_pdf(line)
        encoded = _escape_pdf_text(transliterated).encode("latin-1", "replace").decode("latin-1")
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
    return {"truncated": will_truncate, "original_line_count": original_count, "included_line_count": min(included_count, 90)}


# The Copilot report mirrors the dashboard PDF Composer sections
# (see frontend/app.js buildExecutiveReportHtml). Both the sectioned PDF text
# and the Composer-style HTML are rendered from the same report model so a
# scoped report is genuinely scoped (severity subset or single finding), never
# a flat unfiltered scan-summary blob.
_SCOPE_DESCRIPTION = {
    "full": "Full scan (all severities).",
    "severity": "Scoped to severity: {label}.",
    "finding": "Scoped to a single finding: {label}.",
}


def _scope_line(scope: dict) -> str:
    kind = scope.get("kind", "full")
    template = _SCOPE_DESCRIPTION.get(kind, _SCOPE_DESCRIPTION["full"])
    return template.format(label=scope.get("label", ""))


def _report_pdf_body(model: dict) -> str:
    """Sectioned plain-text rendering of the Composer report model for the PDF."""
    scope = model.get("scope") or {}
    posture = model.get("posture") or {}
    full = model.get("full_summary") or {}
    scoped = model.get("scoped_summary") or {}
    lines: list[str] = [
        f"Scan: {model.get('scan_id')}  |  Generated: {sanitize_text(model.get('timestamp'))}"
        f"  |  Source: {sanitize_text(model.get('source'))}",
        f"Report scope: {_scope_line(scope)}",
        "",
        "Executive summary",
        f"- Posture score: {posture.get('score')}/100 (grade {posture.get('grade')}, trend {posture.get('trend')})",
        f"- {sanitize_text(posture.get('status_text'), 200)}",
        f"- Priority exposure (critical + high): {full.get('critical_high', 0)}",
        "",
        "Risk posture",
        f"- Score {posture.get('score')}/100, grade {posture.get('grade')}",
        f"- Whole-scan files: {full.get('total_files', 0)}"
        f" (critical {full.get('critical', 0)}, high {full.get('high', 0)},"
        f" medium {full.get('medium', 0)}, low {full.get('low', 0)})",
        "",
        "Risk distribution (this report scope)",
    ]
    for item in model.get("distribution") or []:
        lines.append(f"- {item.get('level')}: {item.get('count')}")
    lines.append(f"- Scoped files in this report: {scoped.get('total_files', 0)}")

    lines.extend(["", "Detection signals (this report scope)"])
    signals = model.get("detection_signals") or []
    if signals:
        for item in signals[:12]:
            lines.append(f"- {sanitize_text(item.get('type'), 60)}: {item.get('count')}")
    else:
        lines.append("- No detection signals in scope.")

    lines.extend(["", "Recommended remediation plan"])
    steps = model.get("remediation_steps") or []
    if steps:
        for index, step in enumerate(steps, start=1):
            lines.append(f"{index}. {sanitize_text(step, 200)}")
    else:
        lines.append("- No scoped findings require remediation in this report.")

    comparison = model.get("comparison") or []
    if comparison:
        lines.extend(["", "Scan comparison (latest vs previous)"])
        for row in comparison:
            delta = row.get("delta", 0)
            sign = "+" if delta > 0 else ""
            lines.append(
                f"- {row.get('label')}: {row.get('current')} (prev {row.get('prior')}, delta {sign}{delta})"
            )

    lines.extend(["", "Priority file queue (this report scope)"])
    priority = model.get("priority_files") or []
    if priority:
        for index, row in enumerate(priority, start=1):
            findings = "; ".join(row.get("findings") or []) or "None"
            lines.append(
                f"{index}. {sanitize_text(row.get('name'), 120)} — {row.get('severity')}"
                f" (risk {row.get('risk_score')}) — {sanitize_text(findings, 120)}"
            )
    else:
        lines.append("- No files match this report scope.")

    lines.extend(["", "Full evidence register (this report scope)"])
    register = model.get("evidence_register") or []
    if register:
        for index, row in enumerate(register, start=1):
            action = "; ".join(row.get("actions") or []) or "Review ownership and access"
            lines.append(
                f"{index}. {sanitize_text(row.get('name'), 120)} — {row.get('severity')}"
                f" (risk {row.get('risk_score')}) — action: {sanitize_text(action, 120)}"
            )
    else:
        lines.append("- No evidence rows in this report scope.")

    return "\n".join(lines).strip()


def _render_report_html(model: dict) -> str:
    """Composer-style HTML report (mirrors the dashboard DSPM Assessment Report)."""
    e = html.escape
    scope = model.get("scope") or {}
    posture = model.get("posture") or {}
    full = model.get("full_summary") or {}
    scoped = model.get("scoped_summary") or {}

    def _rows(items: list[dict], cells) -> str:
        if not items:
            return '<tr><td colspan="9">No rows in this report scope.</td></tr>'
        return "".join("<tr>" + "".join(f"<td>{c}</td>" for c in cells(row)) + "</tr>" for row in items)

    dist_rows = "".join(
        f'<tr><td><span class="risk {e(item.get("level",""))}">{e(str(item.get("level","")))}</span></td>'
        f"<td>{e(str(item.get('count', 0)))}</td></tr>"
        for item in model.get("distribution") or []
    )
    signal_rows = "".join(
        f"<tr><td>{e(str(item.get('type','')))}</td><td>{e(str(item.get('count',0)))}</td></tr>"
        for item in (model.get("detection_signals") or [])
    ) or '<tr><td colspan="2">No detection signals in scope.</td></tr>'
    remediation_items = "".join(
        f"<li>{e(str(step))}</li>" for step in (model.get("remediation_steps") or [])
    ) or "<li>No scoped findings require remediation in this report.</li>"
    comparison_rows = "".join(
        f"<tr><td>{e(str(row.get('label','')))}</td><td>{e(str(row.get('current',0)))}</td>"
        f"<td>{e(str(row.get('prior',0)))}</td>"
        f"<td>{'+' if row.get('delta',0) > 0 else ''}{e(str(row.get('delta',0)))}</td></tr>"
        for row in (model.get("comparison") or [])
    ) or '<tr><td colspan="4">Run and save at least two scans to populate comparison.</td></tr>'
    priority_rows = _rows(
        model.get("priority_files") or [],
        lambda row: [
            f"<strong>{e(str(row.get('name','')))}</strong>",
            e(str(row.get("source", ""))),
            f'<span class="risk {e(str(row.get("severity","")))}">{e(str(row.get("severity","")))} {e(str(row.get("risk_score","")))}</span>',
            e("; ".join(row.get("findings") or []) or "None"),
            e("; ".join(row.get("actions") or []) or "Review ownership and access"),
        ],
    )
    register_rows = _rows(
        model.get("evidence_register") or [],
        lambda row: [
            f"<strong>{e(str(row.get('name','')))}</strong>",
            e(str(row.get("path", ""))),
            e(str(row.get("source", ""))),
            f'<span class="risk {e(str(row.get("severity","")))}">{e(str(row.get("severity","")))} {e(str(row.get("risk_score","")))}</span>',
            e("; ".join(row.get("findings") or []) or "None"),
            e("; ".join(row.get("reasons") or []) or ""),
            e("; ".join(row.get("actions") or []) or "Review ownership and access"),
        ],
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{e(str(model.get('title', 'DSPM Assessment Report')))}</title>
<style>
body{{font-family:Arial,Helvetica,sans-serif;margin:28px;color:#0f172a;line-height:1.45}}
h1{{margin:0 0 4px}} h2{{margin:22px 0 6px;border-bottom:2px solid #0f766e;padding-bottom:3px}}
.muted{{color:#64748b}} table{{width:100%;border-collapse:collapse;margin-top:6px;font-size:13px}}
th,td{{border:1px solid #d8dee8;padding:5px 7px;text-align:left;vertical-align:top}}
th{{background:#f1f5f9;text-transform:uppercase;font-size:11px;letter-spacing:.04em}}
.risk{{display:inline-block;border-radius:999px;padding:2px 8px;color:#fff;font-weight:800;font-size:12px}}
.CRITICAL{{background:#9f1239}}.HIGH{{background:#c2410c}}.MEDIUM{{background:#b7791f}}.LOW{{background:#15803d}}
.kpis{{display:flex;gap:10px;flex-wrap:wrap;margin-top:8px}}
.kpi{{border:1px solid #d8dee8;border-radius:12px;padding:8px 14px;min-width:96px}}
.kpi strong{{display:block;font-size:22px}} .scope{{background:#f8fafc;border:1px dashed #cbd5e1;border-radius:12px;padding:10px 12px;margin-top:8px}}
</style></head><body>
<h1>{e(str(model.get('title', 'DSPM Assessment Report')))}</h1>
<p class="muted">Scan {e(str(model.get('scan_id','')))} &middot; generated {e(str(model.get('timestamp','')))}
&middot; tenant {e(str(model.get('tenant','')))} &middot; {full.get('total_files', 0)} files analyzed</p>
<div class="scope"><strong>Report scope:</strong> {e(_scope_line(scope))}
&middot; {scoped.get('total_files', 0)} file(s) in this report</div>

<h2>Executive summary</h2>
<p>{e(str(posture.get('status_text','')))} This pack follows the dashboard PDF Composer structure:
decision summary first, then the evidence register.</p>
<div class="kpis">
<div class="kpi"><span>Posture</span><strong>{posture.get('score')}</strong><span>grade {e(str(posture.get('grade','')))}</span></div>
<div class="kpi"><span>Priority exposure</span><strong>{full.get('critical_high', 0)}</strong><span>critical + high</span></div>
<div class="kpi CRITICAL"><span>Critical</span><strong>{full.get('critical', 0)}</strong></div>
<div class="kpi HIGH"><span>High</span><strong>{full.get('high', 0)}</strong></div>
<div class="kpi MEDIUM"><span>Medium</span><strong>{full.get('medium', 0)}</strong></div>
<div class="kpi LOW"><span>Low</span><strong>{full.get('low', 0)}</strong></div>
</div>

<h2>Risk posture</h2>
<p>Score {posture.get('score')}/100 (grade {e(str(posture.get('grade','')))}, trend {e(str(posture.get('trend','')))}).</p>

<h2>Risk distribution</h2>
<table><thead><tr><th>Severity</th><th>Files in scope</th></tr></thead><tbody>{dist_rows}</tbody></table>

<h2>Detection signals</h2>
<table><thead><tr><th>Type</th><th>Count</th></tr></thead><tbody>{signal_rows}</tbody></table>

<h2>Recommended remediation plan</h2>
<ol>{remediation_items}</ol>

<h2>Scan comparison</h2>
<table><thead><tr><th>Metric</th><th>Latest</th><th>Previous</th><th>Delta</th></tr></thead><tbody>{comparison_rows}</tbody></table>

<h2>Priority file queue</h2>
<table><thead><tr><th>File</th><th>Source</th><th>Risk</th><th>Findings</th><th>Action</th></tr></thead><tbody>{priority_rows}</tbody></table>

<h2>Full evidence register</h2>
<table><thead><tr><th>File</th><th>Path</th><th>Source</th><th>Risk</th><th>Findings</th><th>Reasons</th><th>DLP / action</th></tr></thead><tbody>{register_rows}</tbody></table>
</body></html>"""


def _scope_filename_tag(scope: dict) -> str:
    kind = scope.get("kind", "full")
    if kind == "severity":
        return "_".join(str(s).lower() for s in scope.get("severities") or [])
    if kind == "finding":
        return "finding_" + re.sub(r"[^A-Za-z0-9]+", "-", str(scope.get("finding_ref") or "")).strip("-").lower()[:40]
    return ""


def _resolve_scope(scope: dict | None, filter_severity: str | None) -> dict:
    if scope:
        return dict(scope)
    if filter_severity:
        return {"kind": "severity", "severities": [str(filter_severity).upper()]}
    return {"kind": "full"}


def _previous_scan_summary(tenant_id: str, current_scan_id: str) -> dict | None:
    history = read_scan_history(tenant_id, limit=5)
    # read_scan_history returns oldest-first; the entry before the current scan
    # is the previous scan used for the scan-comparison section.
    previous: dict | None = None
    for entry in history:
        if str(entry.get("scan_id")) == str(current_scan_id):
            break
        previous = entry
    if previous is None and len(history) >= 2 and str(history[-1].get("scan_id")) == str(current_scan_id):
        previous = history[-2]
    return previous.get("summary") if previous else None


def create_report_artifact(
    principal: Principal,
    session_context: dict | None,
    scan_id: str | None = None,
    filter_severity: str | None = None,
    *,
    scope: dict | None = None,
) -> dict:
    report = read_scan_report(principal.tenant_id, scan_id)
    if not report:
        raise ArtifactError("No DSPM scan report is available to export.")
    resolved_scope = _resolve_scope(scope, filter_severity)
    artifact_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    source_scan_id = str(report.get("scan_id") or scan_id or "latest")
    previous_summary = _previous_scan_summary(principal.tenant_id, source_scan_id)
    model = build_report_model(report, resolved_scope, previous_summary, tenant_id=principal.tenant_id)
    normalized_scope = model.get("scope") or {"kind": "full", "label": "Full scan"}

    tag = _scope_filename_tag(normalized_scope)
    filename = f"dspm_report_{source_scan_id}{('_' + tag) if tag else ''}.pdf"
    safe_filename = re.sub(r"[^A-Za-z0-9_.-]", "_", filename)
    root = _artifact_dir(principal)
    root.mkdir(parents=True, exist_ok=True)
    pdf_path = root / f"{artifact_id}.pdf"
    html_path = root / f"{artifact_id}.html"
    metadata_path = root / f"{artifact_id}.json"
    title = f"DSPM Assessment Report — {normalized_scope.get('label', 'Full scan')}"
    pdf_body = _report_pdf_body(model)
    html_path.write_text(_render_report_html(model), encoding="utf-8")
    pdf_info = _write_simple_pdf(pdf_path, title, pdf_body)
    if not pdf_path.exists():
        raise ArtifactError("Report generation failed. The file could not be written.")
    dl_token = create_artifact_download_token(artifact_id, principal.tenant_id, principal.subject, principal.role)
    filter_severity_meta = (
        normalized_scope.get("label") if normalized_scope.get("kind") == "severity" else None
    )
    metadata = {
        "artifact_id": artifact_id,
        "type": "pdf",
        "filename": safe_filename,
        "download_url": f"/api/v1/copilot/artifacts/{artifact_id}?dl_token={dl_token}",
        "html_download_url": f"/api/v1/copilot/artifacts/{artifact_id}?format=html&dl_token={dl_token}",
        "created_at": created_at,
        "source_scan_id": source_scan_id,
        "filter_severity": filter_severity_meta,
        "scope": normalized_scope,
        "scope_label": normalized_scope.get("label", "Full scan"),
        "media_type": "application/pdf",
        "storage_filename": pdf_path.name,
        "html_storage_filename": html_path.name,
        "truncated": pdf_info["truncated"],
        "original_line_count": pdf_info["original_line_count"],
        "included_line_count": pdf_info["included_line_count"],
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


def artifact_file(principal: Principal, artifact_id: str, format: str = "pdf") -> tuple[Path, dict] | None:
    metadata = load_artifact_metadata(principal, artifact_id)
    if not metadata:
        return None
    storage_key = "html_storage_filename" if format == "html" else "storage_filename"
    filename = str(metadata.get(storage_key) or "")
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:pdf|html)", filename):
        return None
    path = (_artifact_dir(principal) / filename).resolve()
    root = _artifact_dir(principal).resolve()
    if not path.is_file() or root not in path.parents:
        return None
    return path, metadata
