from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "canonical-answer.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402

SCAN_ID = "canonical-answer-scan-20260703"


def run(coro):
    return asyncio.run(coro)


def principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def setup_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"canonical-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files: list[dict] = []
    for index, finding_type in enumerate(("private_key", "api_key", "password", "credit_card"), 1):
        files.append(
            {
                "path": f"C:/Canonical/critical_{index}.env",
                "name": f"critical_{index}.env",
                "source": "local",
                "findings": [
                    {
                        "type": finding_type,
                        "risk": "CRITICAL",
                        "description": "raw secret value sk_live_1234567890 must not be stored",
                        "count": 1,
                    }
                ],
                "risk": {"score": 100 - index, "level": "CRITICAL", "reasons": [finding_type]},
            }
        )
    for index in range(1, 4):
        files.append(
            {
                "path": f"C:/Canonical/medium_{index}.txt",
                "name": f"medium_{index}.txt",
                "source": "local",
                "findings": [{"type": "email", "risk": "MEDIUM", "count": 1}],
                "risk": {"score": 50, "level": "MEDIUM", "reasons": ["email"]},
            }
        )
    for index in range(1, 3):
        files.append(
            {
                "path": f"C:/Canonical/low_{index}.txt",
                "name": f"low_{index}.txt",
                "source": "local",
                "findings": [{"type": "internal_only", "risk": "LOW", "count": 1}],
                "risk": {"score": 15, "level": "LOW", "reasons": ["internal_only"]},
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": SCAN_ID,
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 4, "high": 0, "medium": 3, "low": 2},
            "files": files,
        },
    )
    return principal(tenant_id, username), f"canonical-{tag}-{uuid.uuid4().hex}"


def chat(p: Principal, conv_id: str, message: str, language: str = "en"):
    with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))), \
         patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))), \
         patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))):
        return run(handle_chat(message, p, conv_id, None, selected_language=language))


def session_payload(p: Principal, conv_id: str) -> dict:
    context = run(load_session_context(p, conv_id)) or {}
    payload = context.get("last_answer_structured_payload")
    assert isinstance(payload, dict), context
    return payload


def latest_audit(p: Principal) -> dict:
    return read_audit_log(p.tenant_id, limit=1)[0]["detail"]
