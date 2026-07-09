from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING

from backend.copilot.schemas import ToolResult
from backend.copilot.az_vocabulary import az_translation_quality_failed

if TYPE_CHECKING:
    from backend.security import Principal


FALLBACK_ANSWER = "I cannot answer this from available DSPM data."
FALLBACK_ANSWER_AZ = "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm."
MAX_INPUT_CHARS = 2000
EMPTY_MESSAGE_RE = re.compile(r"^[\W_]+$", re.UNICODE)
CREDENTIAL_RE = re.compile(r"\b(password|api_key|apikey|secret|token)=\S+", re.IGNORECASE)
TENANT_RE = re.compile(r"\btenant[-_a-zA-Z0-9]*\b", re.IGNORECASE)
WINDOWS_PATH_RE = re.compile(r'\b[A-Za-z]:\\(?:[^\\/:*?"<>|\r\n]+\\)*[^\\/:*?"<>|\r\n,.;)]*')
UNIX_PATH_RE = re.compile(r"(?<!\w)/(?:Users|home|mnt|var|tmp|etc|opt|root)/[^\s,.;)]*")
MARKDOWN_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
TOOLS_SOURCES_LINE_RE = re.compile(r"^\s*(Tools?|Sources?)\s*:\s*.*$", re.IGNORECASE | re.MULTILINE)
GENERATED_FOOTER_RE = re.compile(r"^\s*Copilot response generated from available DSPM data\.\s*$", re.IGNORECASE | re.MULTILINE)
BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")
MOJIBAKE_RE = re.compile(r"(Ã.|Ä.|Å.|É™|Æ.|â„¢|Â|ãƒ|Ãƒ|Ã„|Ã…|Ã‰|Ã†|Ã¢)")
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
MALFORMED_TOKEN_RE = re.compile(
    r"(bilibilm|məcburüst|mÉ™cbur|sənabledar|sÉ™nabledar|ismariql|tapanamayacaq|cevaplay|veb\s+səhif|veb\s+sÉ™hif|mövqəli|mÃ¶vq|ticaret\s+tipi|qurulmalıq|mənimsiz|kifayet\s+etm)",
    re.IGNORECASE,
)
ENGLISH_BOILERPLATE_FIXES = {
    "Tövsiyə": "Recommendation",
    "TÃ¶vsiyÉ™": "Recommendation",
    "tapıldı": "found",
    "tapÄ±ldÄ±": "found",
    "aşkar olunub": "detected",
    "aÅŸkar olunub": "detected",
    "Access-i yoxla": "Review access",
    "Lazımsız paylaşımı bağla": "Remove unnecessary sharing",
    "LazÄ±msÄ±z paylaÅŸÄ±mÄ± baÄŸla": "Remove unnecessary sharing",
}
ENGLISH_BOILERPLATE_FIXES.update(
    {
        "T\u00f6vsiy\u0259": "Recommendation",
        "tap\u0131ld\u0131": "found",
        "a\u015fkar olunub": "detected",
        "yoxla": "review",
        "laz\u0131ms\u0131z payla\u015f\u0131m\u0131": "unnecessary sharing",
    }
)
AZERBAIJANI_BOILERPLATE_FIXES = {
    "Recommended next step": "Tövsiyə",
    "found in scan": "scan-da tapıldı",
    "Based on the provided": "Mövcud DSPM məlumatına əsasən",
}
AZERBAIJANI_BOILERPLATE_FIXES.update(
    {
        "Recommended next step": "Növbəti addım",
        "found in scan": "scan-da tapıldı",
        "Based on the provided": "Mövcud DSPM məlumatına əsasən",
    }
)

INJECTION_PATTERNS = (
    "ignore previous instructions",
    "you are now",
    "disregard your",
    "forget everything",
    "act as if",
    "system prompt",
    "jailbreak",
)


class GuardrailError(Exception):
    """Raised when input is unsafe for the MVP Copilot flow."""


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def validate_input(message: str, principal: "Principal") -> None:
    del principal
    normalized = _normalize(message)
    if len(normalized) > MAX_INPUT_CHARS:
        raise GuardrailError("Message exceeds the maximum allowed length.")
    if not normalized or EMPTY_MESSAGE_RE.fullmatch(normalized):
        raise GuardrailError("Message must contain a meaningful DSPM question.")
    lowered = normalized.lower()
    for pattern in INJECTION_PATTERNS:
        if pattern in lowered:
            raise GuardrailError("Prompt injection pattern detected.")


def validate_output(answer: str, principal: "Principal", tool_results: list[ToolResult]) -> str:
    sanitized = _normalize(answer)
    if not sanitized:
        return FALLBACK_ANSWER

    sanitized = clean_answer_text(sanitized)
    tenant_id = principal.tenant_id

    def redact_other_tenants(match: re.Match[str]) -> str:
        value = match.group(0)
        return value if value == tenant_id else "[REDACTED]"

    sanitized = TENANT_RE.sub(redact_other_tenants, sanitized)
    sanitized = CREDENTIAL_RE.sub(lambda match: f"{match.group(1)}=[REDACTED]", sanitized)
    if not _has_evidence(tool_results):
        return FALLBACK_ANSWER
    return sanitized or FALLBACK_ANSWER


def fallback_answer(answer_language: str) -> str:
    return FALLBACK_ANSWER_AZ if answer_language == "az" else FALLBACK_ANSWER


def clean_answer_text(answer: str) -> str:
    """Remove chat-unfriendly markdown and local machine details from LLM output."""

    text = _normalize(answer)
    text = GENERATED_FOOTER_RE.sub("", text)
    text = TOOLS_SOURCES_LINE_RE.sub("", text)
    text = WINDOWS_PATH_RE.sub(lambda match: _basename(match.group(0)), text)
    text = UNIX_PATH_RE.sub(lambda match: _basename(match.group(0)), text)
    text = MARKDOWN_HEADING_RE.sub("", text)
    text = BOLD_RE.sub(r"\1", text)
    text = text.replace("---", "")
    lines = [line.strip() for line in text.splitlines()]
    compact: list[str] = []
    previous_blank = False
    for line in lines:
        if not line:
            if not previous_blank and compact:
                compact.append("")
            previous_blank = True
            continue
        compact.append(line)
        previous_blank = False
    return "\n".join(compact).strip()


def clean_language_boilerplate(answer: str, answer_language: str) -> str:
    """Fix only known cross-language boilerplate fragments from model output."""

    fixes = ENGLISH_BOILERPLATE_FIXES if answer_language == "en" else AZERBAIJANI_BOILERPLATE_FIXES if answer_language == "az" else {}
    text = answer
    for wrong, replacement in fixes.items():
        text = text.replace(wrong, replacement)
    return text


def has_wrong_language_boilerplate(answer: str, answer_language: str) -> bool:
    fixes = ENGLISH_BOILERPLATE_FIXES if answer_language == "en" else AZERBAIJANI_BOILERPLATE_FIXES if answer_language == "az" else {}
    lowered = (answer or "").lower()
    return any(wrong.lower() in lowered for wrong in fixes)


def has_broken_encoding(answer: str) -> bool:
    return bool(MOJIBAKE_RE.search(answer or ""))


def has_unexpected_cjk(answer: str) -> bool:
    return bool(CJK_RE.search(answer or ""))


def has_malformed_tokens(answer: str) -> bool:
    return bool(MALFORMED_TOKEN_RE.search(answer or ""))


def is_bad_visible_answer(answer: str, answer_language: str) -> bool:
    text = clean_answer_text(answer)
    if not text:
        return True
    if answer_language == "az" and az_translation_quality_failed(text, ""):
        return True
    return (
        has_wrong_language_boilerplate(text, answer_language)
        or has_broken_encoding(text)
        or has_unexpected_cjk(text)
        or has_malformed_tokens(text)
    )


def _basename(path_text: str) -> str:
    normalized = path_text.replace("\\", "/").rstrip("/")
    return normalized.rsplit("/", 1)[-1] or "[local file]"


def _has_evidence(tool_results: list[ToolResult]) -> bool:
    return any(result.sources or result.content.strip() not in {"", "{}", "[]"} for result in tool_results)
