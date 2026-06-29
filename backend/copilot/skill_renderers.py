"""Deterministic renderers for DSPM skills.

Each renderer converts structured tool/skill output into a user-facing
text answer without calling the LLM. All renderers support EN + AZ.
"""
from __future__ import annotations

import json
from typing import Any


def render_executive_dashboard(payload: dict, language: str = "en") -> str:
    scan_id = payload.get("scan_id") or "latest scan"
    total = payload.get("total_findings") or payload.get("total_files") or 0
    critical = payload.get("critical_count") or 0
    high = payload.get("high_count") or 0
    medium = payload.get("medium_count") or 0
    low = payload.get("low_count") or 0

    summary = payload.get("summary")
    if isinstance(summary, str):
        try:
            inner = json.loads(summary)
            if isinstance(inner, dict):
                total = inner.get("total_findings") or inner.get("total_files") or total
                critical = inner.get("critical_count") or critical
                high = inner.get("high_count") or high
                medium = inner.get("medium_count") or medium
                low = inner.get("low_count") or low
        except json.JSONDecodeError:
            pass

    if language == "az":
        lines = [
            f"İcmal panel ({scan_id}):",
            "",
            f"Ümumi tapıntılar: {total}",
            f"- CRITICAL: {critical}",
            f"- HIGH: {high}",
            f"- MEDIUM: {medium}",
            f"- LOW: {low}",
        ]
    else:
        lines = [
            f"Executive dashboard ({scan_id}):",
            "",
            f"Total findings: {total}",
            f"- CRITICAL: {critical}",
            f"- HIGH: {high}",
            f"- MEDIUM: {medium}",
            f"- LOW: {low}",
        ]
    return "\n".join(lines)


def render_scan_history(payload: dict, language: str = "en") -> str:
    scans = payload.get("scans") or payload.get("results") or []
    if not scans:
        if language == "az":
            return "Heç bir scan tarixçəsi tapılmadı."
        return "No scan history is available."

    if language == "az":
        lines = [f"Son {len(scans)} scan:"]
    else:
        lines = [f"Recent {len(scans)} scans:"]
    lines.append("")
    for i, scan in enumerate(scans, 1):
        scan_id = scan.get("scan_id") or f"scan-{i}"
        ts = scan.get("timestamp") or scan.get("date") or "unknown"
        total = scan.get("total_findings") or scan.get("file_count") or "?"
        lines.append(f"{i}. {scan_id} — {ts} ({total} findings)")
    return "\n".join(lines)


def render_high_risk_assets(payload: dict, language: str = "en") -> str:
    assets = payload.get("results") or payload.get("assets") or []
    if not assets:
        if language == "az":
            return "Yüksək riskli aktiv tapılmadı."
        return "No high-risk assets found."

    if language == "az":
        lines = [f"Yüksək riskli aktivlər ({len(assets)} tapıldı):"]
    else:
        lines = [f"High-risk assets ({len(assets)} found):"]
    lines.append("")
    for i, asset in enumerate(assets[:10], 1):
        name = asset.get("name") or asset.get("path") or "unknown"
        severity = asset.get("severity") or "unknown"
        score = asset.get("risk_score") if asset.get("risk_score") is not None else "?"
        lines.append(f"{i}. {name} — severity {severity}, risk score {score}")
    return "\n".join(lines)


def render_recent_alerts(payload: dict, language: str = "en") -> str:
    alerts = payload.get("alerts") or payload.get("results") or []
    if not alerts:
        if language == "az":
            return "Son alertlər tapılmadı."
        return "No recent alerts found."

    if language == "az":
        lines = [f"Son alertlər ({len(alerts)} tapıldı):"]
    else:
        lines = [f"Recent alerts ({len(alerts)} found):"]
    lines.append("")
    for i, alert in enumerate(alerts[:10], 1):
        title = alert.get("title") or alert.get("name") or alert.get("message") or "unknown"
        severity = alert.get("severity") or ""
        ts = alert.get("timestamp") or ""
        parts = [f"{i}. {title}"]
        if severity:
            parts.append(f"severity {severity}")
        if ts:
            parts.append(str(ts))
        lines.append(" — ".join(parts))
    return "\n".join(lines)


def render_audit_events(payload: dict, language: str = "en") -> str:
    events = payload.get("events") or payload.get("results") or []
    if not events:
        if language == "az":
            return "Audit hadisəsi tapılmadı."
        return "No audit events found."

    if language == "az":
        lines = [f"Audit hadisələri ({len(events)} tapıldı):"]
    else:
        lines = [f"Audit events ({len(events)} found):"]
    lines.append("")
    for i, event in enumerate(events[:10], 1):
        action = event.get("action") or event.get("event_type") or "unknown"
        user = event.get("user") or event.get("actor") or ""
        ts = event.get("timestamp") or ""
        parts = [f"{i}. {action}"]
        if user:
            parts.append(f"by {user}")
        if ts:
            parts.append(str(ts))
        lines.append(" — ".join(parts))
    return "\n".join(lines)


def render_finding_detail(payload: dict, language: str = "en") -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else payload
    name = item.get("name") or item.get("path") or "unknown item"
    severity = item.get("severity") or "unknown"
    score = item.get("risk_score") if item.get("risk_score") is not None else "unknown"
    risk_types = _extract_risk_types(item)

    if language == "az":
        lines = [
            f"Seçilmiş finding: {name}",
            f"Severity: {severity}",
            f"Risk score: {score}",
        ]
        if risk_types:
            lines.append(f"Aşkarlanan sensitive types: {', '.join(risk_types)}")
        lines.append("Əlavə sahələr mövcud evidence daxilində yoxdursa, onları uydurmuram.")
    else:
        lines = [
            f"Selected finding: {name}",
            f"Severity: {severity}",
            f"Risk score: {score}",
        ]
        if risk_types:
            lines.append(f"Detected sensitive types: {', '.join(risk_types)}")
        lines.append("Unavailable fields are not inferred beyond the provided evidence.")

    scan_id = payload.get("scan_id") or item.get("scan_id")
    if scan_id:
        lines.extend(["", f"Source: scan {scan_id}"])
    return "\n".join(lines)


def render_finding_risk_explanation(payload: dict, language: str = "en") -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else payload
    name = item.get("name") or item.get("path") or "unknown item"
    severity = item.get("severity") or "unknown"
    score = item.get("risk_score") if item.get("risk_score") is not None else "unknown"
    risk_types = _extract_risk_types(item)
    types_str = ", ".join(risk_types) if risk_types else "none recorded"

    if language == "az":
        return (
            f"Seçilmiş tapıntı: {name}\n"
            f"Fayl: {name}\n"
            f"Ciddilik dərəcəsi: {severity}\n"
            f"Risk skoru: {score}\n"
            f"Aşkarlanan həssas məlumat tipləri: {types_str}\n\n"
            f"Risklidir, çünki aşkarlanan həssas dəyərlər credential-ları və ya tənzimlənən məlumatları ifşa edə bilər.\n"
            f"Təsir: icazəsiz giriş, token sui-istifadəsi və ya credential təkrar istifadəsi mümkün ola bilər.\n"
            f"Tövsiyə: girişi məhdudlaşdır, təsdiqlənmiş ifşa olunmuş secret və ya token-ləri rotate et və düzəlişdən sonra yenidən skan et."
        )
    return (
        f"Selected finding: {name}\n"
        f"File: {name}\n"
        f"Severity: {severity}\n"
        f"Risk score: {score}\n"
        f"Detected sensitive types: {types_str}\n\n"
        f"Why it matters: detected sensitive values may expose credentials or regulated data.\n"
        f"Impact: unauthorized access, token misuse, or credential reuse may be possible.\n"
        f"Recommendation: restrict access, rotate confirmed exposed secrets or tokens, and re-scan after remediation."
    )


def render_finding_remediation(payload: dict, language: str = "en") -> str:
    item = payload.get("item") if isinstance(payload.get("item"), dict) else payload
    name = item.get("name") or item.get("path") or "unknown item"
    severity = item.get("severity") or "unknown"
    score = item.get("risk_score") if item.get("risk_score") is not None else "unknown"
    risk_types = _extract_risk_types(item)

    if language == "az":
        lines = [
            f"Seçilmiş finding: {name}",
            f"Severity: {severity}",
            f"Risk score: {score}",
        ]
        if risk_types:
            lines.append(f"Aşkarlanan sensitive types: {', '.join(risk_types)}")
        lines.append("Tövsiyə: access-i məhdudlaşdır, təsdiqlənmiş secret/key/token dəyərlərini rotate et və remediation-dan sonra yenidən scan et.")
    else:
        lines = [
            f"Selected finding: {name}",
            f"Severity: {severity}",
            f"Risk score: {score}",
        ]
        if risk_types:
            lines.append(f"Detected sensitive types: {', '.join(risk_types)}")
        lines.append("Recommended next step: restrict access, rotate confirmed exposed keys/tokens, and re-scan after remediation.")
    return "\n".join(lines)


def _extract_risk_types(item: dict) -> list[str]:
    risk_types = item.get("risk_types")
    if isinstance(risk_types, list):
        return [str(t) for t in risk_types if t]
    findings = item.get("findings")
    if isinstance(findings, list):
        return [
            str(f.get("type"))
            for f in findings
            if isinstance(f, dict) and f.get("type")
        ]
    return []


def render_critical_filter(items: list[dict], language: str = "en") -> str:
    if not items:
        if language == "az":
            return "Tapıntı yoxdur."
        return "No items to filter."

    critical_items = []
    for item in items:
        severity = item.get("severity") or ""
        if isinstance(severity, str) and severity.upper() == "CRITICAL":
            critical_items.append(item)
        else:
            nested_item = item.get("item") or item.get("finding") or {}
            nested_severity = nested_item.get("severity") or ""
            if isinstance(nested_severity, str) and nested_severity.upper() == "CRITICAL":
                critical_items.append(item)

    if not critical_items:
        if language == "az":
            return "Kritik tapıntı tapılmadı."
        return "No critical items found."

    if language == "az":
        return f"{len(critical_items)} kritik tapıntı tapıldı."
    return f"Found {len(critical_items)} critical items."


def render_sort_by_time(items: list[dict], language: str = "en", ascending: bool = False) -> str:
    if not items:
        if language == "az":
            return "Tapıntı yoxdur."
        return "No items to sort."

    time_fields = ("last_seen", "created_at", "updated_at", "detected_at", "timestamp", "time", "scan_time")

    def get_timestamp(item: dict) -> float:
        for field in time_fields:
            val = item.get(field) or item.get("item", {}).get(field) or item.get("finding", {}).get(field)
            if val:
                if isinstance(val, (int, float)):
                    return val
                try:
                    from datetime import datetime
                    parsed = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                    return parsed.timestamp()
                except (ValueError, AttributeError):
                    pass
        return 0

    sorted_items = sorted(items, key=get_timestamp, reverse=not ascending)

    if language == "az":
        order = "ən yenidən ən köhnəyə" if not ascending else "ən köhnədən ən yeniyə"
        return f"Tapıntılar {order} sıralandı ({len(sorted_items)} ədəd)."
    order = "newest first" if not ascending else "oldest first"
    return f"Items sorted by time ({order}): {len(sorted_items)} items."


SKILL_RENDERERS: dict[str, Any] = {
    "render_executive_dashboard": render_executive_dashboard,
    "render_scan_history": render_scan_history,
    "render_high_risk_assets": render_high_risk_assets,
    "render_recent_alerts": render_recent_alerts,
    "render_audit_events": render_audit_events,
    "render_finding_detail": render_finding_detail,
    "render_finding_risk_explanation": render_finding_risk_explanation,
    "render_finding_remediation": render_finding_remediation,
    "render_critical_filter": render_critical_filter,
    "render_sort_by_time": render_sort_by_time,
}


def _recommendation_for_types(risk_types: list[str], language: str) -> str:
    recs_az: list[str] = []
    recs_en: list[str] = []
    seen_en: set[str] = set()
    for rt in risk_types:
        rt_lower = rt.lower()
        if rt_lower in seen_en:
            continue
        seen_en.add(rt_lower)
        if rt_lower == "private_key":
            recs_en.append("rotate the private key immediately, remove it from the file, and store it in a secret manager")
            recs_az.append("private key açarlarını dərhal rotate edin, fayldan çıxarın və secret manager-də saxlayın")
        elif rt_lower == "jwt":
            recs_en.append("invalidate and rotate the token, then remove it from the file")
            recs_az.append("JWT tokeni etibarsız edin, rotate edin və fayldan çıxarın")
        elif rt_lower in ("password", "secret", "api_key"):
            recs_en.append(f"rotate the {rt_lower}, remove from the file, and use a secret manager")
            recs_az.append(f"{rt_lower} açarlarını rotate edin, fayldan silin və secret manager istifadə edin")
        elif rt_lower == "connection_string":
            recs_en.append("rotate database credentials and restrict environment access")
            recs_az.append("database credential-larını rotate edin və access-i məhdudlaşdırın")
        elif rt_lower in ("credit_card", "iban", "financial_data"):
            recs_en.append("restrict file access, mask or remove the financial data, and apply a DLP label")
            recs_az.append("fayla çıxışı məhdudlaşdırın, maliyyə məlumatını maskalayın və DLP label tətbiq edin")
        elif rt_lower in ("email", "phone_number", "pii", "personal_data"):
            recs_en.append("restrict sharing and apply least-privilege access")
            recs_az.append("paylaşımı məhdudlaşdırın və least-privilege access tətbiq edin")
        elif rt_lower == "aws_access_key":
            recs_en.append("rotate the AWS access key immediately and remove hardcoded credentials")
            recs_az.append("AWS access key-i dərhal rotate edin və hardcoded credential-ları silin")
        elif rt_lower == "azure_access_token":
            recs_en.append("revoke and rotate the Azure access token")
            recs_az.append("Azure access token-i revoke edin və rotate edin")
        else:
            recs_en.append("restrict access, quarantine if needed, assign an owner, and verify remediation in the next scan")
            recs_az.append("girişi məhdudlaşdırın, karantinə alın, owner təyin edin və növbəti skanda düzəlişi yoxlayın")
    if language == "az":
        return ". ".join(recs_az) if recs_az else "Faylı karantinə alın, access-i məhdudlaşdırın və növbəti skanda düzəlişi yoxlayın."
    return "; ".join(recs_en) if recs_en else "Restrict access, quarantine if needed, and verify remediation in the next scan."


def render_list_plus_remediation(items: list[dict], scan_id: str | None, language: str = "en") -> str:
    if not items:
        if language == "az":
            return "Bu tapıntı yoxdur."
        return "No findings available."
    lines: list[str] = []
    if language == "az":
        lines.append(f"Son skanda {len(items)} kritik tapıntı və hər biri üçün tövsiyə:")
        lines.append("")
        for idx, item in enumerate(items, 1):
            name = item.get("name") or item.get("path") or "unknown"
            severity = item.get("severity") or "CRITICAL"
            score = item.get("risk_score" if "risk_score" in item else "risk_score") or item.get("risk_score") or "n/a"
            risk_types = _extract_risk_types(item)
            recommendation = _recommendation_for_types(risk_types, "az")
            lines.append(f"{idx}. {name}")
            lines.append(f"   Severity: {severity}")
            lines.append(f"   Risk score: {score}")
            if risk_types:
                lines.append(f"   Detected types: {', '.join(risk_types)}")
            lines.append(f"   Tövsiyə: {recommendation}")
            lines.append("")
        lines.append(f"Evidence: Scan ID: {scan_id or 'latest scan'}")
    else:
        lines.append(f"Here are {len(items)} critical findings from the latest scan with recommendations:")
        lines.append("")
        for idx, item in enumerate(items, 1):
            name = item.get("name") or item.get("path") or "unknown"
            severity = item.get("severity") or "CRITICAL"
            score = item.get("risk_score" if "risk_score" in item else "risk_score") or item.get("risk_score") or "n/a"
            risk_types = _extract_risk_types(item)
            recommendation = _recommendation_for_types(risk_types, "en")
            lines.append(f"{idx}. {name}")
            lines.append(f"   Severity: {severity}")
            lines.append(f"   Risk score: {score}")
            if risk_types:
                lines.append(f"   Detected types: {', '.join(risk_types)}")
            lines.append(f"   Recommendation: {recommendation}")
            lines.append("")
        lines.append(f"Evidence: Scan ID: {scan_id or 'latest scan'}")
    return "\n".join(lines)


def _risk_explanation_for_types(risk_types: list[str], language: str) -> str:
    normalized = {str(rt).lower() for rt in risk_types}
    if language == "az":
        if "private_key" in normalized:
            return "private_key tapıntısı çox risklidir, çünki açar sızarsa sistemlərə icazəsiz giriş mümkün ola bilər."
        if "jwt" in normalized:
            return "JWT tapıntısı risklidir, çünki aktiv token ələ keçirilərsə istifadəçi və ya servis sessiyası sui-istifadə oluna bilər."
        if {"password", "secret", "api_key", "aws_access_key", "azure_access_token"} & normalized:
            return "Sirr və credential tapıntıları risklidir, çünki onlar hesab, servis və data girişini açıq qoya bilər."
        if {"pii", "personal_data", "email", "phone_number"} & normalized:
            return "PII tapıntısı risklidir, çünki şəxsi məlumatların icazəsiz paylaşımı hüquqi və məxfilik problemi yarada bilər."
        return "Bu tapıntı yüksək risk yarada bilər, çünki həssas data və ya zəif access nəzarəti ilə bağlıdır."
    if "private_key" in normalized:
        return "A private_key finding is critical because a leaked key can allow unauthorized access to systems or data."
    if "jwt" in normalized:
        return "A JWT finding is risky because an active token can be abused as a user or service session."
    if {"password", "secret", "api_key", "aws_access_key", "azure_access_token"} & normalized:
        return "Secret or credential findings are risky because they can expose account, service, or data access."
    if {"pii", "personal_data", "email", "phone_number"} & normalized:
        return "PII findings are risky because unauthorized sharing can create privacy and compliance exposure."
    return "This finding can create material risk because it involves sensitive data or weak access control."


def render_teach_dspm(items: list[dict] | None = None, language: str = "en", topic: str | None = None) -> str:
    items = items or []
    first = items[0] if items else {}
    risk_types = _extract_risk_types(first) if first else ([topic] if topic else [])
    example_name = first.get("name") or first.get("path") or "the selected finding"
    recommendation = _recommendation_for_types(risk_types, language)
    risk_text = _risk_explanation_for_types(risk_types, language)

    if language == "az":
        lines = [
            "Qısa izah:",
            risk_text,
            "",
            "Niyə vacibdir:",
            "Bu tip tapıntılar data sızması, icazəsiz giriş və compliance riski yarada bilər. Copilot yalnız mövcud DSPM sübutuna əsaslanır və remediation-un tamamlandığını iddia etmir.",
            "",
            "Addım-addım nə etməli:",
            "1. Tapıntının faylını və risk tipini yoxlayın.",
            "2. Açıq sirr, token və ya açarı dərhal rotate/revoke edin.",
            "3. Həssas dəyəri fayldan çıxarın və secret manager istifadə edin.",
            "4. Fayl paylaşımını və access-i least-privilege prinsipinə endirin.",
            "5. Növbəti skanda tapıntının artıq görünmədiyini yoxlayın.",
            "",
            "Məsələn bu tapıntıda:",
            f"{example_name}: {recommendation}.",
            "",
            "Yoxlama siyahısı:",
            "- Secret/token rotate edilib",
            "- Fayldan həssas dəyər silinib",
            "- Access məhdudlaşdırılıb",
            "- Növbəti skanla təsdiqlənib",
            "",
            "Kiçik test:",
            "Əgər private key repoda tapılıbsa, ilk addım onu sadəcə silmək yox, əvvəlcə rotate/revoke etməkdir.",
        ]
    else:
        lines = [
            "Quick explanation:",
            risk_text,
            "",
            "Why it matters:",
            "These findings can create data exposure, unauthorized access, and compliance risk. Copilot uses available DSPM evidence only and does not claim remediation is complete.",
            "",
            "Step-by-step:",
            "1. Confirm the file and risk type.",
            "2. Rotate or revoke the exposed secret, token, or key immediately.",
            "3. Remove the sensitive value from the file and move it to a secret manager.",
            "4. Reduce sharing and access to least privilege.",
            "5. Verify the finding is gone in the next scan.",
            "",
            "In this finding:",
            f"{example_name}: {recommendation}.",
            "",
            "Checklist:",
            "- Secret/token rotated",
            "- Sensitive value removed from the file",
            "- Access restricted",
            "- Next scan confirms the fix",
            "",
            "Quick check:",
            "If a private key is found in a repository, the first step is not only deleting it; rotate or revoke it first.",
        ]
    if len(items) > 1:
        if language == "az":
            lines.insert(0, f"Bu izah göstərilən {len(items)} tapıntıya tətbiq olunur.")
        else:
            lines.insert(0, f"This guidance applies to the {len(items)} findings shown.")
    return "\n".join(lines)


SKILL_RENDERERS["render_teach_dspm"] = render_teach_dspm


def get_renderer(renderer_name: str | None):
    if not renderer_name:
        return None
    return SKILL_RENDERERS.get(renderer_name)
