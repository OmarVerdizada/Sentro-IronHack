from __future__ import annotations

"""
Simple latency benchmark for DSPM Copilot core routes.

Usage:
    python scripts/benchmark_copilot.py

Runs representative messages through the chat handler with Ollama mocked and
prints timing statistics. This benchmark measures local routing/tool/rendering
overhead, not model latency.
"""

import asyncio
import os
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.security import Principal  # noqa: E402
from backend.store import create_tenant, save_scan_history  # noqa: E402


BENCHMARK_MESSAGES = [
    ("salam", "small_talk"),
    ("necəsən", "small_talk_az"),
    ("hello", "small_talk_en"),
    ("привет", "unsupported_language"),
    ("what can you do", "capability"),
    ("sən nə işlər görə bilirsən", "capability_az"),
    ("show me critical findings", "critical_list"),
    ("list top 5 critical alerts", "critical_list_n"),
    ("show my posture score", "posture"),
    ("list critical findings and explain the first one", "compound"),
]


def _prepare_data(tenant_id: str) -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    files = []
    for index in range(1, 8):
        files.append(
            {
                "path": f"C:/Sensitive/benchmark_secret_{index:03d}.yaml",
                "name": f"benchmark_secret_{index:03d}.yaml",
                "source": "local",
                "findings": [{"type": "private_key_exposure", "risk": "CRITICAL", "description": "Private key exposed", "count": 1}],
                "permissions": {"score": 20, "issues": ["Public link"]},
                "risk": {
                    "score": 100 - index,
                    "level": "CRITICAL",
                    "reasons": ["Private key exposed"],
                    "remediation": {"actions": ["Rotate exposed key"]},
                },
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": "benchmark-scan",
            "timestamp": "2026-06-30T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": len(files), "high": 0, "medium": 0, "low": 0},
            "files": files,
        },
    )


async def _run_once(message: str, label: str, principal: Principal) -> None:
    conversation_id = f"bench-{label}-{time.perf_counter_ns()}"
    await handle_chat(message, principal, conversation_id, None)


async def _run_benchmark() -> dict[str, dict]:
    tenant_id = "benchmark-copilot"
    principal = Principal(subject="benchmark-user", role="viewer", tenant_id=tenant_id)
    _prepare_data(tenant_id)
    results: dict[str, dict] = {}
    provider = AsyncMock(return_value="Mocked local model answer.")

    with patch("backend.copilot.service.call_ollama", provider), patch("backend.copilot.planner.call_ollama", provider), patch("backend.copilot.language_understanding.call_ollama", provider):
        for message, label in BENCHMARK_MESSAGES:
            times: list[float] = []
            await _run_once(message, f"{label}-warmup", principal)
            for _ in range(10):
                t0 = time.monotonic()
                await _run_once(message, label, principal)
                times.append((time.monotonic() - t0) * 1000)
            ordered = sorted(times)
            p95_index = min(len(ordered) - 1, int(len(ordered) * 0.95))
            results[label] = {
                "message": message,
                "mean_ms": round(statistics.mean(times), 1),
                "median_ms": round(statistics.median(times), 1),
                "p95_ms": round(ordered[p95_index], 1),
                "min_ms": round(min(times), 1),
                "max_ms": round(max(times), 1),
            }
    return results


def run_benchmark() -> None:
    results = asyncio.run(_run_benchmark())
    print("\n=== DSPM Copilot Latency Benchmark ===\n")
    print(f"{'Route':<25} {'Mean':>8} {'Median':>8} {'P95':>8} {'Min':>8} {'Max':>8}")
    print("-" * 73)
    for label, stats in results.items():
        print(f"{label:<25} {stats['mean_ms']:>7.1f}ms {stats['median_ms']:>7.1f}ms {stats['p95_ms']:>7.1f}ms {stats['min_ms']:>7.1f}ms {stats['max_ms']:>7.1f}ms")

    print("\n=== Performance Targets ===")
    for label, stats in results.items():
        target = 50 if label in {"small_talk", "small_talk_az", "small_talk_en", "unsupported_language", "capability", "capability_az"} else 200
        status = "PASS" if stats["p95_ms"] < target else "SLOW"
        print(f"{label:<25} P95={stats['p95_ms']:>7.1f}ms  target={target}ms  {status}")


if __name__ == "__main__":
    run_benchmark()
