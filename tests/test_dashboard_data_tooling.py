from __future__ import annotations

import asyncio
import json
import unittest

from backend.copilot import tools
from backend.security import Principal
from backend.store import create_tenant, init_db, save_scan_history


def _save_scan(tenant_id: str) -> None:
    files = []
    for index in range(1, 14):
        files.append(
            {
                "path": f"C:/Dashboard/medium_tooling_{index:03d}.txt",
                "name": f"medium_tooling_{index:03d}.txt",
                "findings": [{"type": "pii", "risk": "MEDIUM", "count": 1}],
                "risk": {"score": 40 + index, "level": "MEDIUM"},
            }
        )
    save_scan_history(
        tenant_id,
        {
            "scan_id": f"{tenant_id}-scan",
            "timestamp": "2026-07-01T00:00:00+00:00",
            "summary": {"total_files": 13, "critical": 0, "high": 0, "medium": 13, "low": 0},
            "files": files,
        },
    )


class DashboardDataToolingTests(unittest.TestCase):
    def test_findings_by_severity_uses_latest_scan_report_data(self):
        tenant_id = "dashboard-tooling-medium"
        init_db()
        try:
            create_tenant(tenant_id, tenant_id)
        except Exception:
            pass
        _save_scan(tenant_id)
        principal = Principal(subject="tooling-viewer", role="viewer", tenant_id=tenant_id)

        result = asyncio.run(tools.get_findings_by_severity(principal, "MEDIUM", limit=2))
        payload = json.loads(result.content)

        self.assertEqual(payload["scan_id"], f"{tenant_id}-scan")
        self.assertEqual(payload["severity"], "MEDIUM")
        self.assertEqual(payload["count"], 13)
        self.assertEqual(payload["returned"], 2)
        self.assertEqual(len(payload["results"]), 2)

    def test_severity_distribution_matches_dashboard_medium_count(self):
        tenant_id = "dashboard-tooling-distribution"
        init_db()
        try:
            create_tenant(tenant_id, tenant_id)
        except Exception:
            pass
        _save_scan(tenant_id)
        principal = Principal(subject="tooling-viewer", role="viewer", tenant_id=tenant_id)

        result = asyncio.run(tools.get_severity_distribution(principal))
        payload = json.loads(result.content)

        self.assertEqual(payload["severity_counts"]["MEDIUM"], 13)
        self.assertEqual(payload["total_findings"], 13)


if __name__ == "__main__":
    unittest.main()
