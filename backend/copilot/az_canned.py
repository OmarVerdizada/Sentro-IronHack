from __future__ import annotations

"""
Predefined safe responses for short small-talk and capability questions.

These are intentionally deterministic because the local 3B model can produce
broken Azerbaijani for open-ended small-talk.

Variant rotation ensures the same message does not return identical text
every time in a session. Rotation is deterministic (not random) based on
session hit count, so tests are stable and no hidden state is stored.

Important:
- Only use for short conversational messages.
- Never use for real DSPM/security tasks.
"""

import re
from dataclasses import dataclass

from backend.copilot.language import normalize_message

_VARIANT_CACHE: dict[str, int] = {}


@dataclass
class CannedFamily:
    id: str
    patterns: list[str]
    en: list[str]
    az: list[str]


CANNED_FAMILIES: list[CannedFamily] = [
    CannedFamily(
        id="greeting",
        patterns=[r"^salam\b", r"^hello\b", r"^hi\b", r"^hey\b", r"^salam necesen\b"],
        en=[
            "Hello! I'm the DSPM Security Copilot. How can I help you with your security findings today?",
            "Hi! I can help with DSPM findings, risks, and remediation steps.",
            "Hello! I'm ready to help analyze your DSPM security data.",
        ],
        az=[
            "Salam! Mən DSPM Təhlükəsizlik Köməkçisiyəm. Bu gün təhlükəsizlik tapıntılarınızla bağlı sizə necə kömək edə bilərəm?",
            "Salam! DSPM tapıntılarınızla bağlı kömək etməyə hazıram.",
            "Salam! Təhlükəsizlik tapıntıları, risklər və tövsiyələr üzrə kömək edə bilərəm.",
        ],
    ),
    CannedFamily(
        id="status",
        patterns=[r"necesen", r"necesin", r"yaxsisan", r"yaxshisan", r"how are you", r"how r u", r"how are u"],
        en=[
            "I'm doing well, thank you! Ready to help with your DSPM data. What would you like to know?",
            "I'm good. I can help you review findings, risks, and remediation steps.",
            "All good. Tell me what DSPM issue you want to inspect.",
        ],
        az=[
            "Yaxşıyam, sağ ol! DSPM məlumatlarınızla bağlı kömək etməyə hazıram. Nə bilmək istəyirsiniz?",
            "Yaxşıyam. İstəsəniz, kritik tapıntıları, riskləri və tövsiyələri göstərə bilərəm.",
            "Hər şey qaydasındadır. Təhlükəsizlik tapıntılarınızı analiz edə bilərəm.",
        ],
    ),
    CannedFamily(
        id="capability",
        patterns=[
            r"neler ede bilir", r"neler edebiler", r"neler edebilir",
            r"ne ede biler", r"ne ede bilersen", r"ne edebilersen", r"ne edebilirsen",
            r"ne bacarir", r"imkanlarin",
            r"what can you do", r"what can u do", r"capabilities", r"what do you do", r"help me with",
        ],
        en=[
            "I can list findings, explain risks, suggest remediation, compare scans, and summarize dashboard posture.",
            "I can help with critical findings, high-risk assets, recent alerts, scan comparison, and remediation guidance.",
            "I can answer DSPM questions using local scan evidence and deterministic tools where possible.",
        ],
        az=[
            "Mən DSPM üzrə kömək edə bilərəm: kritik tapıntıları göstərə, riskləri izah edə, tövsiyə verə və skanları müqayisə edə bilərəm.",
            "Mən DSPM üzrə tapıntı siyahısı, risk izahı, remediation tövsiyəsi, skan müqayisəsi və hesabatlarda kömək edə bilərəm.",
            "Sizə kritik/high tapıntıları tapmaq, hər biri üçün tövsiyə vermək, scan nəticələrini müqayisə etmək və dashboard xülasəsi çıxarmaqda kömək edə bilərəm.",
        ],
    ),
    CannedFamily(
        id="identity",
        patterns=[r"kimisen", r"kimisin", r"sen kimsen", r"who are you", r"what are you"],
        en=["I'm the DSPM AI Security Copilot, an assistant built into your dashboard to help analyze security findings from your data scans."],
        az=["Mən DSPM AI Təhlükəsizlik Köməkçisiyəm. Data skanlarınızdan gələn təhlükəsizlik tapıntılarını təhlil etmək üçün idarə panelinizdə işləyirəm."],
    ),
    CannedFamily(
        id="thanks",
        patterns=[r"^(cox )?sag ol", r"^(cox )?tesekkur", r"^thank", r"^thanks", r"^thx"],
        en=["You're welcome! Let me know if you need anything else."],
        az=["Xahiş edirəm! Başqa bir şey lazım olsa, bildirin."],
    ),
    CannedFamily(
        id="ack",
        patterns=[r"^tamam$", r"^ok\b", r"^okay\b", r"^anladim", r"^basa dusdum", r"^got it", r"^understood", r"^clear"],
        en=["Got it. What would you like to do next?"],
        az=["Başa düşdüm. Növbəti nə etmək istəyirsiniz?"],
    ),
    CannedFamily(
        id="complaint",
        patterns=[
            r"bu ne demekdi",
            r"ne yazmisan",
            r"anlamirsan",
            r"basa dusmursen",
            r"dediklerimi anlamirsan",
            r"meni basa dusmursen",
            r"wrong answer",
            r"you are not understanding",
            r"you do not understand",
        ],
        en=["Sorry, I misunderstood. Send the exact finding, file, or scan question and I will answer more directly."],
        az=["Üzr istəyirəm, sizi düzgün başa düşmədim. Konkret finding, fayl və ya scan sualını yazın, daha dəqiq cavab verim."],
    ),
    CannedFamily(
        id="active",
        patterns=[
            r"isleyirsan", r"isleyirsen", r"isleyir", r"calisir", r"calisirsan",
            r"aktivsen", r"aktivsən", r"burdasan", r"burda san", r"ordasan",
            r"are you working", r"are you active", r"are you there",
            r"is it working", r"do you work", r"can you work", r"is the copilot", r"is the assistant",
        ],
        en=["Yes, I'm working. I can help with DSPM scan summaries, findings, risk explanations, and remediation steps."],
        az=["Bəli, işləyirəm. DSPM scan, finding, risk və remediation suallarında kömək edə bilərəm."],
    ),
    CannedFamily(
        id="ping",
        patterns=[r"^test$", r"^he$", r"^hə$", r"^yox$", r"^no$", r"^yes$", r"^hmm$"],
        en=["Ready to help. What would you like to check in your DSPM data?"],
        az=["Kömək etməyə hazıram. DSPM məlumatlarınızda nə yoxlamaq istəyirsiniz?"],
    ),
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


def get_canned_response(message: str, lang: str, session_id: str | None = None) -> str | None:
    """Return a canned response for simple small-talk/capability messages.

    Variant rotation is deterministic based on session hit count, ensuring
    the same message does not return the exact same text every time within
    a session.

    Args:
        message: The user's input message.
        lang: Target language ("az" or "en").
        session_id: Optional session identifier for hit-count tracking and rotation.

    Returns:
        A canned response string, or None if the message does not match
        any canned pattern or is too long/security-relevant.
    """
    normalized = normalize_message(message)
    if not normalized:
        return None
    if len(normalized) > 80:
        return None
    words = set(normalized.replace("-", " ").split())
    if words & SECURITY_TERMS:
        return None
    target_lang = "az" if lang == "az" else "en"
    for entry in CANNED_FAMILIES:
        for pattern in entry.patterns:
            if re.search(pattern, normalized):
                variants = entry.az if target_lang == "az" else entry.en
                if len(variants) == 1:
                    return variants[0]
                cache_key = f"{session_id or 'anon'}:{entry.id}"
                hit_count = _VARIANT_CACHE.get(cache_key, 0)
                variant_index = hit_count % len(variants)
                _VARIANT_CACHE[cache_key] = hit_count + 1
                return variants[variant_index]
    return None


def get_canned_response_metadata(message: str, lang: str, session_id: str | None = None) -> dict | None:
    """Return route metadata for a canned response without the response text.

    This allows the service layer to record audit information (provider call
    count = 0, final_answer_mode = canned_variant, etc.) without exposing
    hidden reasoning.

    Returns a dict with keys:
        intent, route, response_family, provider_call_count,
        provider_planning_called, provider_final_called, translator_called,
        final_answer_mode, cache_hit, variant_id, variant_count, hit_count

    Returns None if message does not match any canned pattern.
    """
    normalized = normalize_message(message)
    if not normalized:
        return None
    if len(normalized) > 80:
        return None
    words = set(normalized.replace("-", " ").split())
    if words & SECURITY_TERMS:
        return None
    target_lang = "az" if lang == "az" else "en"
    for entry in CANNED_FAMILIES:
        for pattern in entry.patterns:
            if re.search(pattern, normalized):
                variants = entry.az if target_lang == "az" else entry.en
                cache_key = f"{session_id or 'anon'}:{entry.id}"
                hit_count = _VARIANT_CACHE.get(cache_key, 0)
                variant_index = hit_count % len(variants)
                _VARIANT_CACHE[cache_key] = hit_count + 1
                return {
                    "intent": "small_talk_" + entry.id,
                    "route": "canned_fast_path",
                    "response_family": entry.id,
                    "provider_call_count": 0,
                    "provider_planning_called": False,
                    "provider_final_called": False,
                    "translator_called": False,
                    "final_answer_mode": "canned_variant",
                    "cache_hit": hit_count > 0,
                    "variant_id": f"{entry.id}_{variant_index + 1}",
                    "variant_count": len(variants),
                    "hit_count": hit_count + 1,
                }
    return None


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
    {
        "patterns": [
            r"isleyirsan",
            r"isleyirsen",
            r"isleyir",
            r"calisir",
            r"calisirsan",
            r"aktivsen",
            r"aktivsən",
            r"burdasan",
            r"burda san",
            r"ordasan",
            r"are you working",
            r"are you active",
            r"are you there",
            r"is it working",
            r"do you work",
            r"can you work",
            r"is the copilot",
            r"is the assistant",
        ],
        "en": "Yes, I'm working. I can help with DSPM scan summaries, findings, risk explanations, and remediation steps.",
        "az": "Bəli, işləyirəm. DSPM scan, finding, risk və remediation suallarında kömək edə bilərəm.",
    },
    {
        "patterns": [
            r"^test$",
            r"^he$",
            r"^hə$",
            r"^yox$",
            r"^no$",
            r"^yes$",
            r"^hmm$",
        ],
        "en": "Ready to help. What would you like to check in your DSPM data?",
        "az": "Kömək etməyə hazıram. DSPM məlumatlarınızda nə yoxlamaq istəyirsiniz?",
    },
    {
        "patterns": [
            r"bu ne demekdi",
            r"bu ne toyreyir",
            r"ne yazmisan onu anlamadim",
            r"neyi yazmisan",
            r"ne dedin",
            r"sen ne dedin",
            r"ne demek istedin",
            r"basa dusmedim",
            r"anlamadim",
            r"dediklerini anlamadim",
        ],
        "en": "I apologize if my previous answer was unclear. I can show findings and recommendations together when you ask for them.",
        "az": "Üzr istəyirəm, əvvəlki cavabım aydın olmamışdı. İstədiyiniz zaman tapıntıları və tövsiyələri birlikdə göstərə bilərəm.",
    },
    {
        "patterns": [
            r"dediklerimi anlamirsan",
            r"anlamirsan",
            r"anlayabilmirsen",
            r"basa dusmursen",
            r"sen dediklerimi yaxsi anlayabilmirsen",
            r"mence sen dediklerimi yaxsi anlayabilmirsen",
            r"eyni anda birden artiq is",
            r"beraber isleye bilmirsen",
            r"birlikde ede bilmirsen",
        ],
        "en": "I apologize for the confusion. I can handle multiple DSPM tasks in one message. For example, I can show 3 critical findings and provide a recommendation for each one together.",
        "az": "Üzr istəyirəm, sizi düzgün başa düşmədim. Bir mesajda bir neçə DSPM tapşırığını birlikdə yerinə yetirə bilərəm. Məsələn, 3 kritik tapıntını göstərib hər biri üçün tövsiyəni birlikdə verə bilərəm.",
    },
    {
        "patterns": [
            r"uzr istiyirem",
            r"ozur dilerim",
            r"bagislayin",
            r"dogru deyil",
            r"yanlish cavab",
            r"duzgun cavab deyil",
        ],
        "en": "I apologize. Let me provide the correct information.",
        "az": "Üzr istəyirəm. Düzgün məlumat verirəm.",
    },
    {
        "patterns": [
            r"yeniden cehd edirəm",
            r"yeniden sinayiram",
            r"tekrar deneyelim",
        ],
        "en": "Let me try again with the correct information.",
        "az": "Düzgün məlumatla yenidən cəhd edirəm.",
    },
]
