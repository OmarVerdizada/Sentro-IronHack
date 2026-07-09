from __future__ import annotations

import json
import unittest

from backend.copilot.schemas import SourceRef, ToolResult
from backend.copilot.session_context import build_context
from backend.security import Principal


def _principal() -> Principal:
    return Principal(subject="prompt5-session-user", role="viewer", tenant_id="prompt5-session-tenant")


def _tool_result(items: list[dict], *, selection_mode: str = "random", severity: str = "HIGH") -> ToolResult:
    payload = {
        "scan_id": "prompt5-session-scan",
        "result_type": f"{severity.lower()}_findings",
        "severity": severity,
        "selection_mode": selection_mode,
        "count": len(items),
        "returned": len(items),
        "results": items,
    }
    return ToolResult(
        tool_name="get_findings_by_severity",
        content=json.dumps(payload, ensure_ascii=False),
        sources=[
            SourceRef(type="finding", scan_id="prompt5-session-scan", path=item["name"], severity=item["severity"], risk_score=item["risk_score"])
            for item in items
        ],
        token_count=1,
    )


class SessionSelectionMemoryTests(unittest.TestCase):
    def test_selection_metadata_is_stored(self):
        item = {
            "id": "high_7.txt",
            "name": "high_7.txt",
            "severity": "HIGH",
            "risk_score": 87,
            "findings": [{"type": "secret", "count": 1}],
        }

        context = build_context(_principal(), "prompt5-session-conv", "list_plus_remediation", "az", [_tool_result([item])], "answer")

        self.assertEqual(context["last_requested_severity"], "HIGH")
        self.assertEqual(context["last_requested_limit"], 1)
        self.assertEqual(context["last_selection_mode"], "random")
        self.assertEqual(context["last_task_type"], "list_plus_remediation")
        self.assertEqual(context["last_shown_items"][0]["id"], "high_7.txt")
        self.assertIn("high_7.txt", context["avoided_item_ids"])

    def test_selection_memory_is_capped(self):
        items = [
            {
                "id": f"high_{index}.txt",
                "name": f"high_{index}.txt",
                "severity": "HIGH",
                "risk_score": 100 - index,
                "findings": [{"type": "secret", "count": 1}],
            }
            for index in range(1, 80)
        ]

        context = build_context(_principal(), "prompt5-session-cap", "severity_findings_list", "en", [_tool_result(items, selection_mode="top")], "answer")

        self.assertLessEqual(len(context["last_shown_items"]), 20)
        self.assertLessEqual(len(context["avoided_item_ids"]), 50)


if __name__ == "__main__":
    unittest.main()
