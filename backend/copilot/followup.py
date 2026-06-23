from __future__ import annotations

from dataclasses import dataclass

from backend.copilot.language import LanguageIntent, normalize_message


@dataclass(frozen=True)
class FollowUp:
    kind: str
    confidence: float


NEXT_STEP_PATTERNS = (
    "what should i do now",
    "what next",
    "what should we do",
    "give remediation",
    "remediation ver",
    "indi ne etmeliyem",
    "sonra ne edim",
    "ne etmeliyik",
)
EXPLAIN_PATTERNS = (
    "explain this",
    "why is this risky",
    "bunu izah et",
    "niye risklidir",
)
REPORT_PATTERNS = (
    "make this a report",
    "export this",
    "export this as pdf",
    "turn this into pdf",
    "bunu report et",
    "report hazirla",
    "bunu pdf et",
    "pdf cixart",
)
COMPARE_PATTERNS = (
    "compare with previous scan",
    "evvelki scan ile muqayise et",
)
SUMMARY_PATTERNS = (
    "summarize this",
    "xulase et",
)


def detect_followup(message: str) -> FollowUp | None:
    normalized = normalize_message(message)
    checks = (
        ("remediation", NEXT_STEP_PATTERNS),
        ("explain", EXPLAIN_PATTERNS),
        ("report", REPORT_PATTERNS),
        ("scan_comparison", COMPARE_PATTERNS),
        ("summary", SUMMARY_PATTERNS),
    )
    for kind, patterns in checks:
        if any(pattern in normalized for pattern in patterns):
            return FollowUp(kind=kind, confidence=0.92)
    if normalized in {"bunu et", "buna bax", "this", "bunu"}:
        return FollowUp(kind="summary", confidence=0.65)
    return None


def has_usable_context(context: dict | None) -> bool:
    if not context:
        return False
    if context.get("last_scan_id") or context.get("last_tool_names"):
        return True
    entities = context.get("last_entities") or {}
    return any(entities.get(key) for key in ("files", "assets", "findings", "alerts"))


def clarification(metadata: LanguageIntent) -> str:
    if metadata.language == "az":
        return "Neyi nəzərdə tutduğunu bir az dəqiqləşdir: scan, finding, alert, yoxsa remediation?"
    return "What should I use as the context: a scan, finding, alert, or remediation item?"


def answer_followup(followup: FollowUp, context: dict, metadata: LanguageIntent) -> str:
    return _answer_az(followup, context) if metadata.language == "az" else _answer_en(followup, context)


def _context_label_en(context: dict) -> str:
    intent = context.get("last_intent") or "previous DSPM results"
    if intent == "critical_alerts":
        return "the critical alerts/findings we just reviewed"
    if intent == "high_risk_assets":
        return "the high-risk assets we just reviewed"
    if intent == "latest_scan":
        return "the latest scan we just reviewed"
    if intent == "remediation":
        return "the remediation items we just reviewed"
    return "the previous DSPM context"


def _context_label_az(context: dict) -> str:
    intent = context.get("last_intent") or "əvvəlki DSPM konteksti"
    if intent == "critical_alerts":
        return "indicə baxdığımız critical alert/finding-lər"
    if intent == "high_risk_assets":
        return "indicə baxdığımız yüksək riskli asset-lər"
    if intent == "latest_scan":
        return "indicə baxdığımız son scan"
    if intent == "remediation":
        return "indicə baxdığımız remediation maddələri"
    return "əvvəlki DSPM konteksti"


def _actions(context: dict) -> list[str]:
    stored = [str(item) for item in context.get("last_recommended_actions") or [] if str(item).strip()]
    return stored[:4]


def _answer_en(followup: FollowUp, context: dict) -> str:
    label = _context_label_en(context)
    if followup.kind == "remediation":
        actions = _actions(context) or [
            "Review access to the affected files.",
            "Remove unnecessary sharing.",
            "Rotate exposed secrets, private keys, and credentials.",
            "Re-scan after remediation.",
        ]
        lines = [f"Based on {label}, start with these steps:"]
        lines.extend(f"{idx}. {action}" for idx, action in enumerate(actions, 1))
        lines.append("I can also turn this into a short remediation plan.")
        return "\n".join(lines)
    if followup.kind == "report":
        return (
            f"I can prepare a report from {label}. Backend PDF generation is not enabled yet, "
            "so use the Reporting Center PDF composer for now, or ask me for a concise remediation report draft."
        )
    if followup.kind == "scan_comparison":
        return "Scan comparison is not fully wired into Copilot yet. I can use the latest scan context, but a dedicated previous-scan comparison tool is still needed."
    if followup.kind == "explain":
        return f"Based on {label}, the risk comes from sensitive findings, exposure, or remediation evidence in the latest DSPM data. Ask for a specific file if you want a deeper explanation."
    return f"Summary of {label}: {context.get('last_tool_result_summary') or 'DSPM context is available for this conversation.'}"


def _answer_az(followup: FollowUp, context: dict) -> str:
    label = _context_label_az(context)
    if followup.kind == "remediation":
        actions = _actions(context) or [
            "Təsirlənən faylların access-lərini yoxla.",
            "Lazımsız paylaşımı bağla.",
            "Exposed secret, private key və credential-ləri rotate et.",
            "Remediation-dan sonra yenidən scan et.",
        ]
        lines = [f"Bu {label} əsasında ilk addımlar belədir:"]
        lines.extend(f"{idx}. {action}" for idx, action in enumerate(actions, 1))
        lines.append("İstəsən, bunu qısa remediation plan formasına sala bilərəm.")
        return "\n".join(lines)
    if followup.kind == "report":
        return (
            f"Bu {label} əsasında report hazırlamaq olar. Backend PDF generasiyası hələ qoşulmayıb, "
            "ona görə indi Reporting Center-də PDF composer-dən istifadə et və ya məndən qısa remediation report draft istə."
        )
    if followup.kind == "scan_comparison":
        return "Scan müqayisəsi Copilot-da hələ tam qoşulmayıb. Son scan kontekstindən istifadə edə bilərəm, amma əvvəlki scan üçün ayrıca comparison tool lazımdır."
    if followup.kind == "explain":
        return f"Bu {label} üzrə risk sensitive finding, exposure və ya remediation sübutlarından gəlir. Daha dərin izah üçün konkret fayl adını de."
    return f"Bu {label} üzrə qısa xülasə: {context.get('last_tool_result_summary') or 'Bu conversation üçün DSPM konteksti mövcuddur.'}"
