from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.store import DATA_DIR


def _safe(value: str) -> str:
    return "".join(ch for ch in value if ch.isalnum() or ch in {"-", "_"})[:80] or "default"


def _conversation_path(tenant_id: str, conversation_id: str) -> Path:
    return DATA_DIR / "copilot" / _safe(tenant_id) / "conversations" / f"{_safe(conversation_id)}.jsonl"


def new_conversation_id() -> str:
    return "conv-" + uuid4().hex[:12]


async def load_history(tenant_id: str, conversation_id: str, max_turns: int = 6) -> list[dict]:
    path = _conversation_path(tenant_id, conversation_id)

    def read() -> list[dict]:
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [{"role": row.get("role"), "content": row.get("content", "")} for row in rows[-max_turns * 2 :]]

    try:
        return await asyncio.to_thread(read)
    except (OSError, json.JSONDecodeError):
        return []

async def save_turn(tenant_id: str, conversation_id: str, user_message: str, assistant_message: str, tools_used: list[str], sources: list[dict]) -> None:
    path = _conversation_path(tenant_id, conversation_id)
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        {"role": "user", "content": user_message, "timestamp": now},
        {"role": "assistant", "content": assistant_message, "timestamp": now, "tools_used": tools_used, "sources": sources},
    ]

    def write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.to_thread(write)


async def list_conversations(tenant_id: str) -> list[dict]:
    root = DATA_DIR / "copilot" / _safe(tenant_id) / "conversations"

    def scan() -> list[dict]:
        if not root.exists():
            return []
        summaries = []
        for path in sorted(root.glob("*.jsonl"), key=lambda item: item.stat().st_mtime, reverse=True):
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            summaries.append({"conversation_id": path.stem, "message_count": len(lines)})
        return summaries

    try:
        return await asyncio.to_thread(scan)
    except OSError:
        return []


async def load_full_conversation(tenant_id: str, conversation_id: str) -> list[dict]:
    path = _conversation_path(tenant_id, conversation_id)

    def read() -> list[dict]:
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    try:
        return await asyncio.to_thread(read)
    except (OSError, json.JSONDecodeError):
        return []
