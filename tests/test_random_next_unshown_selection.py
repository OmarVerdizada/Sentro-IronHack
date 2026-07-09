from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest


_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.setdefault("DSPM_DB_PATH", os.path.join(_tmpdir.name, "dspm-prompt5-tools.sqlite"))
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")

from backend.copilot import tools  # noqa: E402
from backend.security import Principal  # noqa: E402
from backend.store import create_tenant, create_user, save_scan_history  # noqa: E402
from backend.security import hash_password  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def _principal(tenant_id: str = "prompt5-tools", username: str = "prompt5-tools-viewer") -> Principal:
    return Principal(subject=username, role="viewer", tenant_id=tenant_id)


def _setup_scan(tenant_id: str = "prompt5-tools", username: str = "prompt5-tools-viewer") -> None:
    try:
        create_tenant(tenant_id, tenant_id)
    except Exception:
        pass
    try:
        create_user(username, hash_password("Password123"), "viewer", tenant_id, username)
    except Exception:
        pass
    files = []
    for index, score in enumerate((96, 92, 88, 84), 1):
        files.append(
            {
                "path": f"C:/Prompt5/high_{index}.txt",
                "name": f"high_{index}.txt",
                "source": "local",
                "findings": [{"type": "secret", "risk": "HIGH", "description": "Secret", "count": 1}],
                "risk": {"score": score, "level": "HIGH", "reasons": ["Secret"], "remediation": {"actions": ["Rotate"]}},
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": "prompt5-tools-scan",
            "timestamp": "2026-07-02T00:00:00+00:00",
            "source": "local",
            "summary": {"total_files": len(files), "critical": 0, "high": len(files), "medium": 0, "low": 0},
            "files": files,
        },
    )


class RandomNextUnshownToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _setup_scan()

    def test_random_high_returns_one_item_with_seed(self):
        result = _run(
            tools.get_findings_by_severity(
                _principal(),
                "HIGH",
                limit=1,
                selection_mode="random",
                seed="stable-test-seed",
            )
        )

        payload = json.loads(result.content)
        self.assertEqual(payload["severity"], "HIGH")
        self.assertEqual(payload["selection_mode"], "random")
        self.assertEqual(payload["returned"], 1)
        self.assertEqual(len(payload["results"]), 1)
        self.assertEqual(payload["results"][0]["severity"], "HIGH")

    def test_random_excludes_shown_ids(self):
        principal = _principal()
        first = _run(
            tools.get_findings_by_severity(
                principal,
                "HIGH",
                limit=1,
                selection_mode="random",
                seed="stable-test-seed",
            )
        )
        first_payload = json.loads(first.content)
        first_id = first_payload["results"][0]["id"]

        second = _run(
            tools.get_findings_by_severity(
                principal,
                "HIGH",
                limit=1,
                selection_mode="random",
                exclude_ids=[first_id],
                seed="stable-test-seed",
            )
        )
        second_payload = json.loads(second.content)

        self.assertEqual(second_payload["returned"], 1)
        self.assertNotEqual(second_payload["results"][0]["id"], first_id)

    def test_next_unshown_honors_excluded_ids(self):
        result = _run(
            tools.get_findings_by_severity(
                _principal(),
                "HIGH",
                limit=1,
                selection_mode="next_unshown",
                exclude_ids=["high_1.txt"],
            )
        )

        payload = json.loads(result.content)
        self.assertEqual(payload["selection_mode"], "next_unshown")
        self.assertEqual(payload["returned"], 1)
        self.assertEqual(payload["results"][0]["id"], "high_2.txt")

    def test_existing_top_list_preserved(self):
        result = _run(tools.get_findings_by_severity(_principal(), "HIGH", limit=3))

        payload = json.loads(result.content)
        self.assertEqual(payload["selection_mode"], "top")
        self.assertEqual(payload["returned"], 3)
        self.assertEqual([item["id"] for item in payload["results"]], ["high_1.txt", "high_2.txt", "high_3.txt"])


if __name__ == "__main__":
    unittest.main()
