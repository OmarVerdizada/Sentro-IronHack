from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch

_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "contract-integration.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

from backend.security import Principal, hash_password  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402
from backend.copilot.service import handle_chat  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(username: str, tenant_id: str):
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_tenant(tenant_id: str, username: str):
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass


def _save_contract_scan(tenant_id: str):
    save_scan_history(
        tenant_id,
        {
            "scan_id": "contract-scan-001",
            "timestamp": "2026-07-01T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": 4, "critical": 2, "high": 1, "medium": 1, "low": 0},
            "files": [
                {
                    "path": "C:/Sensitive/alpha.env",
                    "name": "alpha.env",
                    "findings": [{"type": "api_key", "risk": "CRITICAL", "count": 1}],
                    "risk": {"level": "CRITICAL", "score": 99, "reasons": ["api_key"], "remediation": {"actions": ["Rotate key"]}},
                },
                {
                    "path": "C:/Sensitive/beta.yaml",
                    "name": "beta.yaml",
                    "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
                    "risk": {"level": "CRITICAL", "score": 95, "reasons": ["private_key"], "remediation": {"actions": ["Rotate key"]}},
                },
                {
                    "path": "C:/Sensitive/gamma.json",
                    "name": "gamma.json",
                    "findings": [{"type": "pii", "risk": "HIGH", "count": 1}],
                    "risk": {"level": "HIGH", "score": 80, "reasons": ["pii"], "remediation": {"actions": ["Restrict access"]}},
                },
                {
                    "path": "C:/Sensitive/delta.txt",
                    "name": "delta.txt",
                    "findings": [{"type": "pii", "risk": "MEDIUM", "count": 1}],
                    "risk": {"level": "MEDIUM", "score": 55, "reasons": ["pii"], "remediation": {"actions": ["Review sharing"]}},
                },
            ],
        },
    )


class CopilotContractIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tenant = "contract-int-tenant"
        cls.user = "contract-int-user"
        _setup_tenant(cls.tenant, cls.user)
        _save_contract_scan(cls.tenant)

    def test_bad_transcript_routes_are_deterministic_and_current_message_language(self):
        principal = _principal(self.user, self.tenant)
        conv_id = "contract-transcript-001"

        with patch("backend.copilot.planner.call_ollama") as planner_call, \
             patch("backend.copilot.service.call_ollama") as service_call:
            greeting = _run(handle_chat("how are u", principal, conv_id, None))
            count = _run(handle_chat("Son scanda tapılan critical alertlərin sayın ver", principal, conv_id, None))
            top = _run(handle_chat("Give me top 5 critical alert", principal, conv_id, None))
            complaint = _run(handle_chat("wrong answer", principal, conv_id, None))
            capability = _run(handle_chat("what can you do", principal, conv_id, None))

        planner_call.assert_not_called()
        service_call.assert_not_called()

        # Each message is answered in its own current-turn language: the English
        # turns are English and the Azerbaijani count turn is Azerbaijani.
        self.assertEqual(greeting.language, "en")
        self.assertEqual(greeting.intent, "small_talk")
        self.assertEqual(greeting.tools_used, [])
        self.assertIn("DSPM", greeting.answer)

        self.assertEqual(count.language, "az")
        self.assertEqual(count.intent, "severity_distribution")
        self.assertEqual(count.tools_used, ["structured_count_findings"])
        self.assertIn("2", count.answer)
        self.assertNotIn("alpha.env", count.answer)

        self.assertEqual(top.language, "en")
        self.assertEqual(top.intent, "critical_findings")
        self.assertEqual(top.tools_used, ["get_findings_by_severity"])
        self.assertIn("alpha.env", top.answer)
        self.assertIn("beta.yaml", top.answer)
        self.assertNotIn("Recommended next step", top.answer)

        self.assertEqual(complaint.language, "en")
        self.assertEqual(complaint.intent, "correction")
        self.assertEqual(complaint.tools_used, [])
        self.assertNotIn("alpha.env", complaint.answer)

        self.assertEqual(capability.language, "en")
        self.assertEqual(capability.intent, "capability")
        self.assertEqual(capability.tools_used, [])
        # Concise positive capability answer, no "Supported/Unsupported" sections.
        self.assertIn("I can", capability.answer)
        self.assertNotIn("Unsupported", capability.answer)


if __name__ == "__main__":
    unittest.main()
