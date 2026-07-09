from __future__ import annotations

import unittest

from tests._canonical_answer_harness import chat, latest_audit, setup_tenant


FORBIDDEN_CONTINUATION_TEXT = (
    "Cavab dili qarışmışdı",
    "Cavabda dil qarışığı aşkarlandı",
    "sualı təkrar göndərin",
    "Mövcud DSPM məlumatlarına əsasən buna cavab verə bilmirəm",
    "Say, siyahı və ya müqayisə sualını yazın",
)


class P1ScopedFollowupResolutionTests(unittest.TestCase):
    def test_random_one_detail_uses_medium_scope(self) -> None:
        principal, conv_id = setup_tenant("p1-random-medium")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        response = chat(principal, conv_id, "random biri haqqında məlumat ver", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", response.answer)
        self.assertIn("medium_", response.answer.lower())
        self.assertNotIn("CRITICAL", response.answer)
        self.assertNotIn("Hansını açmağımı", response.answer)
        self.assertEqual(audit.get("task_frame_action"), "random_detail", audit)
        self.assertEqual(audit.get("task_frame_scope_values"), "MEDIUM", audit)
        self.assertEqual(audit.get("task_frame_selection_policy"), "random_stable", audit)
        self.assertEqual(audit.get("selected_finding_suppressed"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_biri_haqqinda_dedim_fulfills_scoped_task(self) -> None:
        principal, conv_id = setup_tenant("p1-biri-dedim")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        chat(principal, conv_id, "random biri haqqında məlumat ver", language="az")
        response = chat(principal, conv_id, "biri haqqında dedim", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        for forbidden in FORBIDDEN_CONTINUATION_TEXT:
            self.assertNotIn(forbidden, response.answer)
        self.assertEqual(audit.get("short_followup_resolved"), True, audit)
        self.assertEqual(audit.get("task_frame_used"), True, audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_selected_finding_outside_frame_is_rejected(self) -> None:
        principal, conv_id = setup_tenant("p1-reject-selected")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        response = chat(principal, conv_id, "biri haqqında dedim", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        self.assertEqual(audit.get("route_rejected"), True, audit)
        self.assertEqual(audit.get("rejection_reason"), "selected_finding_outside_active_scope", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_another_one_within_scoped_frame(self) -> None:
        principal, conv_id = setup_tenant("p1-another-medium")

        chat(principal, conv_id, "sistemdə neçə medium alert var?", language="az")
        first = chat(principal, conv_id, "random biri haqqında məlumat ver", language="az")
        second = chat(principal, conv_id, "başqa biri ver", language="az")
        audit = latest_audit(principal)

        self.assertIn("MEDIUM", first.answer)
        self.assertIn("MEDIUM", second.answer)
        self.assertNotIn("CRITICAL", second.answer)
        self.assertNotEqual(first.answer, second.answer)
        self.assertEqual(audit.get("task_frame_scope_values"), "MEDIUM", audit)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)

    def test_low_count_then_detail_still_uses_low_scope(self) -> None:
        principal, conv_id = setup_tenant("p1-low-still-passes")

        chat(principal, conv_id, "show 1 critical finding", language="az")
        chat(principal, conv_id, "neçə ədəd low tapıntı var", language="az")
        response = chat(principal, conv_id, "haqqında məlumat ver", language="az")
        audit = latest_audit(principal)

        self.assertIn("LOW", response.answer)
        self.assertNotIn("CRITICAL", response.answer)
        self.assertEqual(audit.get("provider_call_count"), 0, audit)


if __name__ == "__main__":
    unittest.main()
