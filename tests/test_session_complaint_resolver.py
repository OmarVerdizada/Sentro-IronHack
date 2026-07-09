from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.copilot.language import analyze_message
from backend.copilot.planner import plan_request


SESSION_WITH_SELECTED_ITEM = {
    "last_result_type": "medium_findings",
    "last_shown_items": [
        {"index": 1, "name": "medium_project_013.txt", "severity": "MEDIUM", "safe_identifier": "medium_project_013.txt"},
        {"index": 2, "name": "medium_project_012.txt", "severity": "MEDIUM", "safe_identifier": "medium_project_012.txt"},
    ],
    "current_item": {"name": "medium_project_013.txt", "severity": "MEDIUM"},
}


class SessionComplaintResolverTests(unittest.TestCase):
    def test_complaints_do_not_request_selected_item_evidence(self):
        messages = [
            "Why give information about that alert i didnt want",
            "are u okay?",
            "you are not okay",
            "now?",
            "niye?",
            "bes indi nece?",
            "ne elaqe",
            "bu nedi cixartdin indi",
        ]
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))):
            for message in messages:
                metadata = analyze_message(message)
                plan = asyncio.run(plan_request(message, SESSION_WITH_SELECTED_ITEM))
                self.assertEqual(metadata.intent, "complaint_or_misunderstanding", message)
                expected_task = "complaint_about_wrong_route" if message in {
                    "Why give information about that alert i didnt want",
                    "ne elaqe",
                } else "complaint"
                expected_intent = expected_task if expected_task != "complaint" else "complaint_or_misunderstanding"
                self.assertEqual(plan.task_type, expected_task, message)
                self.assertEqual(plan.intent, expected_intent, message)
                self.assertFalse(plan.requires_evidence, message)
                self.assertEqual(plan.source, "none", message)

    def test_short_count_correction_inherits_medium_context(self):
        with patch("backend.copilot.planner.call_ollama", new=AsyncMock(side_effect=AssertionError("planner provider called"))):
            plan = asyncio.run(plan_request("niye verebilmiyesen ki 13 eded var da", SESSION_WITH_SELECTED_ITEM))
        self.assertEqual(plan.task_type, "severity_count")
        self.assertEqual(plan.intent, "finding_search")
        self.assertTrue(plan.requires_evidence)
        self.assertEqual(plan.source, "latest_scan")


if __name__ == "__main__":
    unittest.main()
