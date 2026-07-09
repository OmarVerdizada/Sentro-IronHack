from __future__ import annotations

import asyncio
import os
import re
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Callable
from unittest import TestCase
from unittest.mock import AsyncMock, patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "golden-transcripts.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.copilot.schemas import ChatResponse  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402
from backend.copilot.session_context import load_session_context  # noqa: E402
from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, read_audit_log, save_scan_history  # noqa: E402


DEFAULT_FORBIDDEN_AZ_STRINGS = (
    "Azərbaycanca cavab:",
    "Azerbaijani answer:",
    "Report artifact is ready",
    "Download:",
    "Source scan:",
    "I apologize",
    "You can download",
    "In the context of DSPM",
    "unauthorized giriş",
    "restrict giriş",
    "reviewyın",
    "reviewndı",
    "Göstərilən 10 nəticə",
    "the selected finding",
)

_MOJIBAKE_FORBIDDEN_AZ_STRINGS = (
    "AzÉ™rbaycanca cavab:",
    "Azerbaijani answer:",
    "Report artifact is ready",
    "Download:",
    "Source scan:",
    "I apologize",
    "You can download",
    "In the context of DSPM",
    "unauthorized giriÅŸ",
    "restrict giriÅŸ",
    "reviewyÄ±n",
    "reviewndÄ±",
    "GÃ¶stÉ™rilÉ™n 10 nÉ™ticÉ™",
    "the selected finding",
)


@dataclass(frozen=True)
class GoldenTurn:
    user: str
    expected_contains: list[str] = field(default_factory=list)
    forbidden_contains: list[str] = field(default_factory=list)
    must_contain: list[str] = field(default_factory=list)
    must_not_contain: list[str] = field(default_factory=list)
    forbidden_prefixes: list[str] = field(default_factory=list)
    forbidden_language_fragments: list[str] = field(default_factory=list)
    max_answer_words: int | None = None
    expected_situation_id: str | None = None
    expected_situation_family: str | None = None
    expected_response_mode: str | None = None
    expected_provider_mode: str | None = None
    expected_route_id: str | None = None
    expected_answer_type: str | None = None
    expected_situation_final_source: str | None = None
    expected_verbalizer_used: bool | None = None
    expected_verbalizer_fallback_used: bool | None = None
    expected_arbiter_used: bool | None = None
    expected_arbiter_situation_id: str | None = None
    expected_provider_final_called: bool | None = None
    expected_provider_planning_called: bool | None = None
    expected_translator_called: bool | None = None
    expected_verbalizer_call_count: int | None = None
    expected_arbiter_call_count: int | None = None
    expected_planner_call_count: int | None = None
    expected_final_provider_call_count: int | None = None
    expected_provider_call_count: int | None = None
    expected_translator_call_count: int | None = None
    expected_metric: str | None = None
    expected_task_type: str | None = None
    expected_intent: str | None = None
    expected_selected_finding_used: bool | None = None
    expected_shown_list_used: bool | None = None
    expected_count_scope_used: bool | None = None
    expected_artifact_scope_used: bool | None = None
    expected_canonical_answer_used: bool | None = None
    expected_language: str | None = None
    expected_payload_answer_type: str | None = None
    expected_payload_metric: str | None = None
    expect_payload: bool = False
    assert_fn: Callable[[TestCase, "GoldenTurnResult"], None] | None = None


@dataclass(frozen=True)
class GoldenTurnResult:
    index: int
    user: str
    response: ChatResponse
    audit: dict
    context: dict
    payload: dict | None


@dataclass(frozen=True)
class GoldenTranscriptResult:
    principal: Principal
    conversation_id: str
    turns: list[GoldenTurnResult]


def run(coro):
    return asyncio.run(coro)


def make_principal(tenant_id: str, username: str) -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _file(name: str, severity: str, score: int, finding_type: str) -> dict:
    return {
        "path": f"C:/Golden/{name}",
        "name": name,
        "source": "local",
        "findings": [{"type": finding_type, "risk": severity, "count": 1}],
        "risk": {
            "score": score,
            "level": severity,
            "reasons": [finding_type],
            "remediation": {"actions": ["Review access"]},
        },
    }


def setup_golden_tenant(tag: str) -> tuple[Principal, str]:
    tenant_id = f"golden-{tag}-{uuid.uuid4().hex[:8]}"
    username = f"{tenant_id}-viewer"
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass

    previous = [
        _file("legacy_key.env", "CRITICAL", 94, "private_key"),
        _file("old_high_token.txt", "HIGH", 82, "api_key"),
        _file("shared_medium.csv", "MEDIUM", 50, "email"),
        _file("resolved_low.txt", "LOW", 20, "internal_only"),
    ]
    latest = [
        _file("critical_key.env", "CRITICAL", 99, "private_key"),
        _file("critical_api.env", "CRITICAL", 98, "api_key"),
        _file("critical_card.csv", "CRITICAL", 95, "credit_card"),
        _file("critical_hr.xlsx", "CRITICAL", 91, "payroll_context"),
        _file("high_key.pem", "HIGH", 88, "private_key"),
        _file("high_email.xlsx", "HIGH", 76, "email"),
        _file("high_finance.csv", "HIGH", 75, "iban"),
        _file("medium_email_1.txt", "MEDIUM", 55, "email"),
        _file("medium_phone_2.txt", "MEDIUM", 48, "phone_number"),
        _file("medium_payroll_3.xlsx", "MEDIUM", 46, "payroll_context"),
        _file("low_internal_1.txt", "LOW", 20, "internal_only"),
        _file("low_confidential_2.txt", "LOW", 18, "confidential_keyword"),
    ]
    save_scan_history(
        tenant_id,
        {
            "scan_id": "golden-previous-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(previous), "critical": 1, "high": 1, "medium": 1, "low": 1},
            "files": previous,
        },
    )
    save_scan_history(
        tenant_id,
        {
            "scan_id": "golden-latest-scan",
            "timestamp": "2026-07-03T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(latest), "critical": 4, "high": 3, "medium": 3, "low": 2},
            "files": latest,
        },
    )
    principal = make_principal(tenant_id, username)
    return principal, f"golden-{tag}-{uuid.uuid4().hex}"


def latest_audit(principal: Principal) -> dict:
    rows = read_audit_log(principal.tenant_id, limit=1)
    return rows[0]["detail"] if rows else {}


def _patch_providers():
    return (
        patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))),
        patch("backend.copilot.service.call_ollama", new=AsyncMock(side_effect=AssertionError("final provider called"))),
        patch("backend.copilot.language_understanding.call_ollama", new=AsyncMock(side_effect=AssertionError("language provider called"))),
    )


def _assert_contains(testcase: TestCase, answer: str, needle: str, msg: str) -> None:
    if needle.startswith("re:"):
        testcase.assertRegex(answer, needle[3:], msg)
    else:
        testcase.assertIn(needle, answer, msg)


def _assert_not_contains(testcase: TestCase, answer: str, needle: str, msg: str) -> None:
    if needle.startswith("re:"):
        testcase.assertIsNone(re.search(needle[3:], answer), msg)
    else:
        testcase.assertNotIn(needle, answer, msg)


def run_golden_transcript(
    testcase: TestCase,
    name: str,
    turns: list[GoldenTurn],
    *,
    language: str = "az",
    principal: Principal | None = None,
    conversation_id: str | None = None,
) -> GoldenTranscriptResult:
    if principal is None or conversation_id is None:
        principal, conversation_id = setup_golden_tenant(name)
    results: list[GoldenTurnResult] = []

    for index, turn in enumerate(turns, start=1):
        label = f"turn {index} user={turn.user!r}"
        with testcase.subTest(transcript=name, turn=index, user=turn.user):
            p1, p2, p3 = _patch_providers()
            with p1, p2, p3:
                response = run(handle_chat(turn.user, principal, conversation_id, None, selected_language=language))
            audit = latest_audit(principal)
            response_metadata = response.metadata or {}
            if isinstance(response_metadata, dict):
                merged_audit = dict(response_metadata)
                merged_audit.update(audit)
                audit = merged_audit
            context = run(load_session_context(principal, conversation_id)) or {}
            payload = context.get("last_answer_structured_payload")
            if payload is not None:
                testcase.assertIsInstance(payload, dict, f"{label}: session payload must be a dict")

            result = GoldenTurnResult(
                index=index,
                user=turn.user,
                response=response,
                audit=audit,
                context=context,
                payload=payload if isinstance(payload, dict) else None,
            )

            answer = response.answer or ""
            forbidden = list(_MOJIBAKE_FORBIDDEN_AZ_STRINGS)
            forbidden.extend(DEFAULT_FORBIDDEN_AZ_STRINGS)
            forbidden.extend(turn.forbidden_contains)
            for fragment in forbidden:
                _assert_not_contains(testcase, answer, fragment, f"{label}: forbidden text {fragment!r} found in answer:\n{answer}")
            for fragment in [*turn.expected_contains, *turn.must_contain]:
                _assert_contains(testcase, answer, fragment, f"{label}: expected text {fragment!r} missing from answer:\n{answer}")
            for fragment in [*turn.must_not_contain, *turn.forbidden_language_fragments]:
                _assert_not_contains(testcase, answer, fragment, f"{label}: forbidden text {fragment!r} found in answer:\n{answer}")
            for prefix in turn.forbidden_prefixes:
                testcase.assertFalse(answer.lstrip().startswith(prefix), f"{label}: forbidden prefix {prefix!r} found in answer:\n{answer}")
            if turn.max_answer_words is not None:
                testcase.assertLessEqual(len(answer.split()), turn.max_answer_words, f"{label}: answer exceeded max words:\n{answer}")

            if turn.expected_task_type is not None:
                testcase.assertEqual(response.task_type, turn.expected_task_type, f"{label}: task_type mismatch")
            if turn.expected_intent is not None:
                testcase.assertEqual(response.intent, turn.expected_intent, f"{label}: intent mismatch")
            if turn.expected_language is not None:
                testcase.assertEqual(response.language, turn.expected_language, f"{label}: response language mismatch")
                testcase.assertEqual(audit.get("response_language"), turn.expected_language, f"{label}: audit response_language mismatch: {audit}")

            audit_expectations = {
                "situation_id": turn.expected_situation_id,
                "situation_family": turn.expected_situation_family,
                "situation_response_mode": turn.expected_response_mode,
                "situation_provider_mode": turn.expected_provider_mode,
                "route_id": turn.expected_route_id,
                "answer_type": turn.expected_answer_type,
                "situation_final_source": turn.expected_situation_final_source,
                "fast_verbalizer_used": turn.expected_verbalizer_used,
                "fast_verbalizer_fallback_used": turn.expected_verbalizer_fallback_used,
                "situation_arbiter_used": turn.expected_arbiter_used,
                "situation_arbiter_situation_id": turn.expected_arbiter_situation_id,
                "verbalizer_call_count": turn.expected_verbalizer_call_count,
                "arbiter_call_count": turn.expected_arbiter_call_count,
                "planner_call_count": turn.expected_planner_call_count,
                "final_provider_call_count": turn.expected_final_provider_call_count,
                "translator_call_count": turn.expected_translator_call_count,
                "metric_name": turn.expected_metric,
                "provider_call_count": turn.expected_provider_call_count,
                "provider_planning_called": turn.expected_provider_planning_called,
                "provider_final_called": turn.expected_provider_final_called,
                "translator_called": turn.expected_translator_called,
                "selected_finding_used": turn.expected_selected_finding_used,
                "shown_list_used": turn.expected_shown_list_used,
                "count_scope_used": turn.expected_count_scope_used,
                "artifact_scope_used": turn.expected_artifact_scope_used,
                "canonical_answer_used": turn.expected_canonical_answer_used,
            }
            for key, expected in audit_expectations.items():
                if expected is not None:
                    actual = audit.get(key)
                    if isinstance(expected, bool) and actual is None:
                        actual = False
                    testcase.assertEqual(actual, expected, f"{label}: audit {key} mismatch: {audit}")

            if turn.expect_payload:
                testcase.assertIsInstance(result.payload, dict, f"{label}: expected canonical session payload")
            if turn.expected_payload_answer_type is not None:
                testcase.assertIsInstance(result.payload, dict, f"{label}: expected payload answer_type")
                testcase.assertEqual(result.payload.get("answer_type"), turn.expected_payload_answer_type, f"{label}: payload mismatch")
            if turn.expected_payload_metric is not None:
                testcase.assertIsInstance(result.payload, dict, f"{label}: expected payload metric")
                testcase.assertEqual(
                    (result.payload.get("metric") or {}).get("name"),
                    turn.expected_payload_metric,
                    f"{label}: payload metric mismatch: {result.payload}",
                )
            if turn.assert_fn is not None:
                turn.assert_fn(testcase, result)

            results.append(result)

    return GoldenTranscriptResult(principal=principal, conversation_id=conversation_id, turns=results)
