"""Manual Situation Intelligence runtime smoke checks.

This script is intentionally not part of unittest discovery. It sends only safe
social/ambiguous drafts to the local provider when Ollama is available and
prints safe role-budget metadata. No scan data, findings, secrets, artifact ids,
URLs, files, or user history are sent.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.copilot.llm_client import check_ollama_model_health
from backend.copilot.situation_arbiter import (
    SituationArbiterRequest,
    allowed_situation_ids,
    run_situation_arbiter,
)
from backend.copilot.situation_policy import SituationCandidate, build_decision_from_candidate, get_policy
from backend.copilot.verbalizer import VerbalizerRequest, run_fast_verbalizer


def _decision(situation_id: str):
    policy = get_policy(situation_id)
    return build_decision_from_candidate(
        SituationCandidate(
            situation_id=situation_id,
            confidence=0.95,
            priority=policy.priority,
            matched=True,
            reason="manual smoke",
            signals=("smoke",),
        )
    )


async def main() -> int:
    health = await check_ollama_model_health(ttl_seconds=0)
    if not health.is_healthy:
        print(f"SMOKE SKIPPED: local provider unavailable ({health.status}/{health.detail_code})")
        return 0

    os.environ["COPILOT_FAST_VERBALIZER"] = "1"
    verbalizer_result = await run_fast_verbalizer(
        VerbalizerRequest(
            safe_draft="Thanks. I will keep DSPM answers short and useful.",
            situation_decision=_decision("social.thanks"),
            target_language="en",
            style_hint="short, professional",
            max_words=20,
            max_tokens=64,
            timeout_ms=1500,
            metadata={"conversation_id": "manual-smoke"},
        )
    )
    print("verbalizer:", verbalizer_result.text)
    print("verbalizer_metadata:", json.dumps(verbalizer_result.metadata, ensure_ascii=False, sort_keys=True))

    arbiter_result = await run_situation_arbiter(
        SituationArbiterRequest(
            message="this situation is ambiguous",
            normalized_message="this situation is ambiguous",
            target_language="en",
            context_summary={
                "has_active_scan": False,
                "has_selected_finding": False,
                "has_shown_list": False,
                "has_count_scope": False,
                "has_artifact_scope": False,
                "has_previous_answer": False,
                "target_language": "en",
            },
            deterministic_decision=_decision("unknown.needs_ai_arbiter"),
            deterministic_candidates=(),
            allowed_situation_ids=allowed_situation_ids(),
            timeout_ms=2000,
        )
    )
    print("arbiter_metadata:", json.dumps(arbiter_result.to_metadata(), ensure_ascii=False, sort_keys=True))
    print("SMOKE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
