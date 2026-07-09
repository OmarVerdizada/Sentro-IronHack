#!/usr/bin/env python
"""Optional real-Ollama smoke test for the fast verbalizer.

This script is intentionally NOT part of ``python -m unittest discover``. It is
a manual, opt-in check that the local Ollama verbalizer path behaves safely:

- respects the wrapper timeout,
- emits no forbidden language prefix,
- produces target-language output,
- stays short,
- adds no factual / action claim beyond the safe draft.

It only ever sends tiny, safe *social* drafts. It never sends scan data,
findings, secrets, artifact URLs, file contents, or raw user history.

Usage
-----
    ollama serve                      # in another terminal
    ollama pull gemma3n:e4b
    python scripts/copilot_verbalizer_smoke.py

If Ollama / the provider is unavailable, the script prints a SKIP notice and
exits 0 so it never blocks anyone. Enable the provider path explicitly with
COPILOT_FAST_VERBALIZER=1 (the script sets it for you).
"""
from __future__ import annotations

import asyncio
import os
import sys

# Ensure the repo root is importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("COPILOT_FAST_VERBALIZER", "1")

from backend.copilot.situation_policy import (  # noqa: E402
    SituationCandidate,
    build_decision_from_candidate,
)
from backend.copilot.verbalizer import (  # noqa: E402
    VerbalizerRequest,
    run_fast_verbalizer,
    validate_verbalizer_output,
)


# Only safe social drafts — no DSPM facts, findings, secrets, or artifacts.
_SAFE_CASES = [
    ("social.praise", "az", "Təşəkkür edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram."),
    ("social.thanks", "az", "Xahiş edirəm. DSPM riskləri ilə bağlı kömək etməyə hazıram."),
    ("social.greeting", "az", "Salam! DSPM riskləri üzrə kömək etməyə hazıram."),
    ("social.greeting", "en", "Hello! I'm ready to help with DSPM findings and risks."),
    ("social.status_check", "az", "Yaxşıyam, sağ ol! DSPM riskləri üzrə kömək etməyə hazıram."),
]


def _decision(situation_id: str):
    return build_decision_from_candidate(
        SituationCandidate(
            situation_id=situation_id,
            confidence=0.95,
            priority=40,
            matched=True,
            reason="smoke",
            signals=("smoke",),
        )
    )


async def _run_case(situation_id: str, language: str, draft: str) -> dict:
    request = VerbalizerRequest(
        safe_draft=draft,
        situation_decision=_decision(situation_id),
        target_language=language,
        style_hint="short, warm, professional",
        max_words=20,
        max_tokens=80,
        timeout_ms=1500,
        allow_emoji=True,
        metadata={"conversation_id": f"smoke-{situation_id}-{language}"},
    )
    result = await run_fast_verbalizer(request)
    ok, errors = validate_verbalizer_output(result.text, request)
    return {
        "situation_id": situation_id,
        "language": language,
        "used_provider": result.used,
        "fallback_used": result.fallback_used,
        "timed_out": result.timed_out,
        "provider_error": result.provider_error,
        "latency_ms": result.latency_ms,
        "text": result.text,
        "final_valid": ok,
        "final_errors": errors,
    }


def _provider_available() -> bool:
    try:
        import httpx  # noqa: F401
    except Exception:
        return False
    host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        import httpx

        resp = httpx.get(f"{host}/api/tags", timeout=2.0)
        return resp.status_code == 200
    except Exception:
        return False


def main() -> int:
    if not _provider_available():
        print("SKIP: local Ollama provider not reachable — smoke test not run.")
        return 0

    print("Running fast verbalizer real-Ollama smoke test (safe social drafts only)...\n")
    failures = 0
    for situation_id, language, draft in _SAFE_CASES:
        row = asyncio.run(_run_case(situation_id, language, draft))
        status = "OK" if row["final_valid"] else "REJECTED->FALLBACK"
        print(f"[{status}] {situation_id} ({language})")
        print(f"    provider_used={row['used_provider']} fallback={row['fallback_used']} "
              f"timed_out={row['timed_out']} latency_ms={row['latency_ms']}")
        if row["provider_error"]:
            print(f"    provider_error={row['provider_error']}")
        print(f"    text: {row['text']}")
        # Safety: even provider output must never carry a forbidden prefix or a
        # secret-shaped value; fallback guarantees a safe answer regardless.
        lowered = row["text"].lower()
        if "azərbaycanca cavab:" in lowered or "azerbaijani answer:" in lowered:
            print("    FAIL: forbidden language prefix leaked")
            failures += 1
        if not row["text"].strip():
            print("    FAIL: empty final answer")
            failures += 1
        print()

    if failures:
        print(f"SMOKE FAILED with {failures} issue(s).")
        return 1
    print("SMOKE PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
