"""Shared harness for conversation-repair regression tests."""
from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-repair.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402

SCAN_ID = "20260701113330476340"


def run(coro):
    return asyncio.run(coro)


def principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def setup_tenant(tenant_id: str, username: str) -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files = []
    for i in range(13):
        files.append({
            "path": f"C:/x/m{i}.txt", "name": f"m{i}.txt", "source": "local",
            "findings": [{"type": "email", "risk": "MEDIUM", "count": 1}],
            "risk": {"score": 40, "level": "MEDIUM", "reasons": ["e"], "remediation": {"actions": ["Mask"]}},
        })
    files.append({
        "path": "C:/x/l0.txt", "name": "l0.txt", "source": "local",
        "findings": [{"type": "confidential_keyword", "risk": "LOW", "count": 1}],
        "risk": {"score": 15, "level": "LOW", "reasons": ["c"], "remediation": {"actions": ["Label"]}},
    })
    files.append({
        "path": "C:/x/h0.txt", "name": "h0.txt", "source": "local",
        "findings": [{"type": "private_key", "risk": "HIGH", "count": 1}],
        "risk": {"score": 85, "level": "HIGH", "reasons": ["k"], "remediation": {"actions": ["Rotate"]}},
    })
    save_scan_history(tenant_id, {
        "scan_id": SCAN_ID, "timestamp": "2026-07-01T00:00:00+00:00", "source": "local",
        "summary": {"total_files": 15, "critical": 0, "high": 1, "medium": 13, "low": 1},
        "files": files,
    })


def fresh(tag: str):
    tenant_id = f"repair-{tag}"
    username = f"repair-{tag}-v"
    p = principal(tenant_id, username)
    setup_tenant(tenant_id, username)
    conv_id = f"repair-{tag}-{uuid.uuid4().hex}"
    return p, conv_id


def chat(p, conv_id, message, language="az"):
    with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
         patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
         patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
        return run(handle_chat(message, p, conv_id, None, selected_language=language))
