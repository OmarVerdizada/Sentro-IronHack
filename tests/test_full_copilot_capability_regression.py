from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from backend.copilot.service import handle_chat
from backend.security import Principal, hash_password
from backend.store import create_tenant, create_user, save_scan_history


def _run(coro):
    return asyncio.run(coro)


def _setup(tenant_id: str, user_id: str) -> Principal:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(user_id, hash_password("Password123"), "viewer", tenant_id, user_id)
    except Exception:
        pass
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-01T00:00:00+00:00",
            "source": "local",
            "summary": {"critical": 2, "high": 1},
            "files": [
                {"name": "alpha.env", "findings": [{"type": "api_key"}], "risk": {"level": "CRITICAL", "score": 99}},
                {"name": "beta.yaml", "findings": [{"type": "private_key"}], "risk": {"level": "CRITICAL", "score": 95}},
                {"name": "gamma.json", "findings": [{"type": "pii"}], "risk": {"level": "HIGH", "score": 80}},
            ],
        },
    )
    return Principal(subject=user_id, role="viewer", tenant_id=tenant_id)


class FullCopilotCapabilityRegressionTests(unittest.TestCase):
    def test_known_bad_transcript_stays_deterministic_and_clean(self):
        principal = _setup("full-capability-regression", "full-capability-user")
        conv_id = "full-capability-conversation"

        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            greeting = _run(handle_chat("how are u", principal, conv_id, None))
            count = _run(handle_chat("Son scanda tapılan critical alertlərin sayın ver", principal, conv_id, None))
            top = _run(handle_chat("Give me top 5 critical alert", principal, conv_id, None))
            complaint = _run(handle_chat("wrong answer", principal, conv_id, None))
            capability = _run(handle_chat("what can you do", principal, conv_id, None))

        planner_call.assert_not_called()
        service_call.assert_not_called()

        self.assertEqual(greeting.intent, "small_talk")
        self.assertEqual(greeting.tools_used, [])

        self.assertEqual(count.language, "az")
        self.assertEqual(count.intent, "severity_distribution")
        self.assertIn("2", count.answer)
        self.assertNotIn("alpha.env", count.answer)

        # "Give me top 5 critical alert" is an English request, so the answer is
        # rendered in English while keeping the same intent and tool.
        self.assertEqual(top.language, "en")
        self.assertEqual(top.intent, "critical_findings")
        self.assertEqual(top.tools_used, ["get_findings_by_severity"])
        self.assertIn("alpha.env", top.answer)
        self.assertIn("critical", top.answer.lower())
        self.assertNotIn("Tövsiyə", top.answer)
        self.assertNotIn("Recommended next step", top.answer)

        self.assertEqual(complaint.tools_used, [])
        self.assertNotIn("alpha.env", complaint.answer)

        # "what can you do" is English, so the capability answer is English.
        self.assertEqual(capability.tools_used, [])
        self.assertEqual(capability.language, "en")
        # Concise positive capability answer, no "Supported/Unsupported" sections.
        self.assertIn("I can", capability.answer)
        self.assertNotIn("Unsupported", capability.answer)


if __name__ == "__main__":
    unittest.main()
