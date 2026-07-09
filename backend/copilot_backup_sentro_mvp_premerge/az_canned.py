from __future__ import annotations

"""
Predefined safe responses for short small-talk and capability questions.

These are intentionally deterministic because the local 3B model can produce
broken Azerbaijani for open-ended small-talk.

Important:
- Only use for short conversational messages.
- Never use for real DSPM/security tasks.
"""

import re

from backend.copilot.language import normalize_message


CANNED = [
    {
        "patterns": [
            r"^salam\b",
            r"^hello\b",
            r"^hi\b",
            r"^hey\b",
            r"^salam necesen\b",
        ],
        "en": "Hello! I'm the DSPM Security Copilot. How can I help you with your security findings today?",
        "az": "Salam! Mən DSPM Təhlükəsizlik Köməkçisiyəm. Bu gün təhlükəsizlik tapıntılarınızla bağlı sizə necə kömək edə bilərəm?",
    },
    {
        "patterns": [
            r"necesen",
            r"necesin",
            r"yaxsisan",
            r"yaxshisan",
            r"how are you",
            r"how r u",
            r"how are u",
        ],
        "en": "I'm doing well, thank you! Ready to help with your DSPM data. What would you like to know?",
        "az": "Yaxşıyam, sağ ol! DSPM məlumatlarınızla bağlı kömək etməyə hazıram. Nə bilmək istəyirsiniz?",
    },
    {
        "patterns": [
            r"azerbaycan dilinde danisa bilirsen",
            r"azerbaycan dilinde danisirsan",
            r"azerbaycanca danisa bilirsen",
            r"azerbaycanca cavab vere bilirsen",
        ],
        "en": "Yes, I can answer in Azerbaijani or English. Which DSPM data would you like to review?",
        "az": "Bəli, Azərbaycan dilində cavab verə bilərəm. Hansı DSPM məlumatını yoxlamaq istəyirsiniz?",
    },
    {
        "patterns": [
            r"neler ede bilir",
            r"neler edebiler",
            r"neler edebilir",
            r"ne ede biler",
            r"ne ede bilersen",
            r"ne edebilersen",
            r"ne edebilirsen",
            r"ne bacarir",
            r"imkanlarin",
            r"what can you do",
            r"what can u do",
            r"capabilities",
            r"what do you do",
            r"help me with",
        ],
        "en": (
            "I can help you with:\n"
            "- List critical or high findings from the latest scan\n"
            "- Show details for a specific finding or file\n"
            "- Recommend remediation steps\n"
            "- Explain why a finding is risky\n"
            "- Compare scan histories\n"
            "- Generate a security report or export if available\n"
            "- Check compliance implications such as GDPR, PCI-DSS, and ISO 27001\n\n"
            "You can ask in English or Azerbaijani."
        ),
        "az": (
            "Mən sizə aşağıdakılarla kömək edə bilərəm:\n"
            "- Son skandan kritik və ya yüksək tapıntıları siyahılamaq\n"
            "- Müəyyən tapıntı və ya fayl üzrə təfərrüatları göstərmək\n"
            "- Düzəliş addımlarını tövsiyə etmək\n"
            "- Tapıntının niyə riskli olduğunu izah etmək\n"
            "- Skan tarixçələrini müqayisə etmək\n"
            "- Mövcuddursa təhlükəsizlik hesabatı və ya export yaratmaq\n"
            "- GDPR, PCI-DSS və ISO 27001 kimi uyğunluq təsirlərini yoxlamaq\n\n"
            "İngilis və ya Azərbaycan dilində soruşa bilərsiniz."
        ),
    },
    {
        "patterns": [
            r"kimisen",
            r"kimisin",
            r"sen kimsen",
            r"who are you",
            r"what are you",
        ],
        "en": "I'm the DSPM AI Security Copilot, an assistant built into your dashboard to help analyze security findings from your data scans.",
        "az": "Mən DSPM AI Təhlükəsizlik Köməkçisiyəm. Data skanlarınızdan gələn təhlükəsizlik tapıntılarını təhlil etmək üçün idarə panelinizdə işləyirəm.",
    },
    {
        "patterns": [
            r"^(cox )?sag ol",
            r"^(cox )?tesekkur",
            r"^thank",
            r"^thanks",
            r"^thx",
        ],
        "en": "You're welcome! Let me know if you need anything else.",
        "az": "Xahiş edirəm! Başqa bir şey lazım olsa, bildirin.",
    },
    {
        "patterns": [
            r"^tamam$",
            r"^ok\b",
            r"^okay\b",
            r"^anladim",
            r"^basa dusdum",
            r"^got it",
            r"^understood",
            r"^clear",
        ],
        "en": "Got it. What would you like to do next?",
        "az": "Başa düşdüm. Növbəti nə etmək istəyirsiniz?",
    },
]


SECURITY_TERMS = {
    "critical",
    "alert",
    "alerts",
    "finding",
    "findings",
    "scan",
    "history",
    "histories",
    "compare",
    "comparison",
    "timestamp",
    "report",
    "export",
    "risk",
    "remediation",
    "compliance",
    "gdpr",
    "pci",
    "iso",
    "private_key",
    "jwt",
    "api_key",
    "kritik",
    "tapinti",
    "tapintilar",
    "xeberdarliq",
    "skan",
    "tarixce",
    "muqayise",
    "hesabat",
    "duzelis",
}


def get_canned_response(message: str, lang: str) -> str | None:
    normalized = normalize_message(message)
    if not normalized:
        return None

    if len(normalized) > 80:
        return None

    words = set(normalized.replace("-", " ").split())
    if words & SECURITY_TERMS:
        return None

    target_lang = "az" if lang == "az" else "en"
    for entry in CANNED:
        for pattern in entry["patterns"]:
            if re.search(pattern, normalized):
                return entry.get(target_lang) or entry["en"]
    return None
