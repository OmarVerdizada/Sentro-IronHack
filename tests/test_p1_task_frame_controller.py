from __future__ import annotations

import unittest

from backend.copilot.session_context import load_session_context
from tests._canonical_answer_harness import chat, latest_audit, run, setup_tenant


class P1TaskFrameControllerTests(unittest.TestCase):
    def test_task_frame_created_from_medium_alert_count(self) -> None:
        principal, conv_id = setup_tenant("p1-frame-count")

        response = chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        audit = latest_audit(principal)
        context = run(load_session_context(principal, conv_id))
        frame = context.get("active_task_frame")

        self.assertIn("MEDIUM", response.answer)
        self.assertIsInstance(frame, dict, context)
        self.assertEqual(frame.get("action"), "count")
        self.assertEqual(frame.get("scope_kind"), "severity")
        self.assertEqual(frame.get("scope_values"), ["MEDIUM"])
        self.assertEqual(frame.get("object_alias"), "alert_as_finding")
        self.assertEqual(frame.get("metric_name"), "file_level_finding_count")
        self.assertEqual(audit.get("task_frame_controller_used"), True, audit)
        self.assertEqual(audit.get("task_frame_action"), "count", audit)
        self.assertEqual(audit.get("object_alias"), "alert_as_finding", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_no_item_in_explicit_scope_does_not_use_selected_finding(self) -> None:
        principal, conv_id = setup_tenant("p1-no-high")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        response = chat(principal, conv_id, "bir high alert haqqında məlumat ver", language="az")
        audit = latest_audit(principal)

        self.assertIn("HIGH", response.answer)
        self.assertIn("tapıntı yoxdur", response.answer.lower())
        self.assertNotIn("CRITICAL", response.answer)
        self.assertEqual(audit.get("selected_finding_suppressed"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)


if __name__ == "__main__":
    unittest.main()
