from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable

from backend.copilot.az_vocabulary import apply_az_corrections, apply_az_security_vocabulary, az_quality_failed, az_translation_quality_failed
from backend.copilot.guardrails import FALLBACK_ANSWER, FALLBACK_ANSWER_AZ, clean_answer_text
from backend.copilot.llm_client import LLMError, call_ollama

_log = logging.getLogger(__name__)


AZ_QUALITY_FALLBACK_NOTE = (
    "Azerbaijani output quality is currently unreliable with the local model, "
    "so I am showing the answer in English to avoid incorrect wording."
)

LANGUAGE_CAPABILITY_EN = (
    "Yes, I can answer in Azerbaijani. I automatically detect your messages and translate my answers into Azerbaijani. "
    "File names, scan IDs, CRITICAL/HIGH severity values, and technical terms like private_key and jwt may stay unchanged."
)

LANGUAGE_CAPABILITY_AZ = (
    "Bəli, Azərbaycan dilində cavab verə bilərəm. Mesajlarınızı avtomatik tanıyıram və cavablarımı Azərbaycan dilinə tərcümə edirəm. "
    "Fayl adları, scan ID-lər, CRITICAL/HIGH kimi ciddilik dərəcələri və private_key, jwt kimi texniki terminlər dəyişmədən saxlanıla bilər."
)

Provider = Callable[..., Awaitable[str]]


TRANSLATION_SYSTEM = (
    "/no_think\n\n"
    "You are a professional Azerbaijani translator for cybersecurity and DSPM content. "
    "Translate English into correct, natural Azerbaijani. Output only the Azerbaijani translation."
)

TRANSLATION_PROMPT = """Translate the English text into correct, natural Azerbaijani.

Rules:
- Output only Azerbaijani translation.
- Preserve file names, scan IDs, JSON/YAML names, severity values, risk scores, and technical identifiers.
- Keep CRITICAL, HIGH, MEDIUM, LOW unchanged unless the surrounding sentence naturally uses Azerbaijani.
- Keep private_key, jwt, api_key, password unchanged.
- Use correct Azerbaijani grammar.
- Do not mix Russian.
- Do not mix Turkish.
- Do not leave normal English words inside Azerbaijani sentences.
- Keep numbered lists and bullet formatting.

English text:
{english_text}
"""

STRICT_TRANSLATION_PROMPT = TRANSLATION_PROMPT + (
    "\nThe previous translation attempt was rejected for broken Azerbaijani. "
    "Use natural Azerbaijani only and avoid words like tilində, xox, previous, röportlarda, cevaplayarak.\n"
)

STRICT_TRANSLATION_PROMPT += (
    "Output ONLY Azerbaijani. "
    "Do not use English words except technical identifiers. "
    "Do not use Russian or Turkish words. "
    "Preserve file names, scan IDs, CRITICAL/HIGH, private_key, jwt.\n"
)


def deterministic_az_translation(english_text: str) -> str | None:
    text = clean_answer_text(english_text)
    if not text:
        return None
    if text == FALLBACK_ANSWER:
        return FALLBACK_ANSWER_AZ
    if text == LANGUAGE_CAPABILITY_EN:
        return LANGUAGE_CAPABILITY_AZ
    if text == "I will answer in Azerbaijani.":
        return "Azərbaycanca cavab verəcəyəm."
    if text == "I will answer in English.":
        return "İngiliscə cavab verəcəyəm."
    if text.startswith("Mən bacarıram:") or text.startswith("M\u0259n bacarıram:"):
        return text
    if text.startswith("Mən DSPM Köməkçisiyəm"):
        return text
    if text.startswith("Bəli, işləyirəm"):
        return text

    lines = text.splitlines()
    translated: list[str] = []
    handled = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            translated.append("")
            continue
        if stripped == "The current data stores these as critical findings/files, not separate alert objects.":
            translated.append("Mövcud datada bunlar ayrıca xəbərdarlıq obyekti kimi yox, kritik tapıntı/fayl kimi saxlanılır.")
            handled = True
            continue
        match = re.match(r"There are (\d+) alert summary rows, but the latest scan contains (\d+) critical findings/files\.", stripped)
        if match:
            translated.append(
                f"{match.group(1)} xəbərdarlıq xülasəsi sətri var, amma son skanda {match.group(2)} kritik tapıntı/fayl saxlanılır."
            )
            handled = True
            continue
        match = re.match(r"Scan checked: (.+?)\. Total critical findings/files: (\d+)\. Showing (\d+)\.", stripped)
        if match:
            translated.append(f"Yoxlanılan skan: {match.group(1)}. Ümumi kritik tapıntı/fayl: {match.group(2)}. Göstərilən: {match.group(3)}.")
            handled = True
            continue
        match = re.match(r"(\d+)\. (.+?) - severity ([A-Z]+), risk score ([^,]+)(?:, type (.+))?", stripped)
        if match:
            suffix = f", tip {match.group(5)}" if match.group(5) else ""
            translated.append(
                f"{match.group(1)}. {match.group(2)} - ciddilik dərəcəsi {match.group(3)}, risk skoru {match.group(4)}{suffix}"
            )
            handled = True
            continue
        if stripped == "Recommended next step: restrict access, rotate confirmed exposed keys/tokens, and re-scan after remediation.":
            translated.append("Tövsiyə olunan növbəti addım: girişi məhdudlaşdır, təsdiqlənmiş ifşa olunmuş key/token-ləri rotate et və düzəlişdən sonra yenidən skan et.")
            handled = True
            continue
        replacements = {
            "Selected finding:": "Seçilmiş tapıntı:",
            "File:": "Fayl:",
            "Severity:": "Ciddilik dərəcəsi:",
            "Risk score:": "Risk skoru:",
            "Detected sensitive types:": "Aşkarlanan həssas məlumat tipləri:",
            "Recommended next step:": "Tövsiyə olunan növbəti addım:",
            "Why it matters:": "Niyə vacibdir:",
            "Impact:": "Təsir:",
            "Next steps:": "Növbəti addımlar:",
            "Unavailable fields are not inferred beyond the provided evidence.": "Mövcud sübutda olmayan sahələr uydurulmur.",
            "Detected sensitive values may expose credentials or regulated data.": "Aşkarlanan həssas dəyərlər credential-ları və ya tənzimlənən məlumatları ifşa edə bilər.",
            "Unauthorized access, token misuse, or credential reuse may be possible.": "İcazəsiz giriş, token sui-istifadəsi və ya credential təkrar istifadəsi mümkün ola bilər.",
            "Restrict access, rotate confirmed exposed secrets or tokens, and re-scan after remediation.": "Girişi məhdudlaşdır, təsdiqlənmiş ifşa olunmuş secret və ya token-ləri rotate et və düzəlişdən sonra yenidən skan et.",
        }
        phrase_replacements = {
            "detected sensitive values may expose credentials or regulated data.": "aşkarlanan həssas dəyərlər credential-ları və ya tənzimlənən məlumatları ifşa edə bilər.",
            "unauthorized access, token misuse, or credential reuse may be possible.": "icazəsiz giriş, token sui-istifadəsi və ya credential təkrar istifadəsi mümkün ola bilər.",
            "restrict access, rotate confirmed exposed secrets or tokens, and re-scan after remediation.": "girişi məhdudlaşdır, təsdiqlənmiş ifşa olunmuş secret və ya token-ləri rotate et və düzəlişdən sonra yenidən skan et.",
        }
        replaced = stripped
        for source, target in replacements.items():
            if replaced.startswith(source):
                replaced = replaced.replace(source, target, 1)
                handled = True
                break
        for source, target in phrase_replacements.items():
            replaced_next = re.sub(re.escape(source), target, replaced, flags=re.IGNORECASE)
            if replaced_next != replaced:
                replaced = replaced_next
                handled = True
        translated.append(apply_az_security_vocabulary(replaced))
    if not handled:
        return None
    value = "\n".join(translated).strip()
    return value if not az_translation_quality_failed(value, english_text) else None


async def _call_translation_provider(provider: Provider, messages: list[dict[str, str]], temperature: float = 0.1) -> str:
    try:
        return await provider(messages, options={"temperature": temperature})
    except TypeError:
        return await provider(messages)


async def translate_to_azerbaijani(english_text: str, provider: Provider = call_ollama) -> str:
    canonical = clean_answer_text(english_text)
    deterministic = deterministic_az_translation(canonical)
    if deterministic:
        return deterministic

    messages = [
        {"role": "system", "content": TRANSLATION_SYSTEM},
        {"role": "user", "content": TRANSLATION_PROMPT.format(english_text=canonical)},
    ]
    try:
        first = apply_az_corrections(clean_answer_text(await _call_translation_provider(provider, messages, temperature=0.1)))
        failed, _reason = az_quality_failed(first, canonical)
        if not failed:
            return first

        retry_messages = [
            {"role": "system", "content": TRANSLATION_SYSTEM},
            {"role": "user", "content": STRICT_TRANSLATION_PROMPT.format(english_text=canonical)},
        ]
        retry = apply_az_corrections(clean_answer_text(await _call_translation_provider(provider, retry_messages, temperature=0.05)))
        failed, _reason = az_quality_failed(retry, canonical)
        if not failed:
            return retry
    except LLMError:
        pass

    _log.warning("AZ translation failed quality checks twice; returning English text. %s", AZ_QUALITY_FALLBACK_NOTE)
    return canonical
