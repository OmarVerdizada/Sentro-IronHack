from __future__ import annotations

import unittest

from tests._repair_harness import SCAN_ID, chat, fresh, load_session_context, run


class AggregateScopeRemediationTests(unittest.TestCase):
    def test_medium_low_count_returns_only_requested_severities(self):
        p, conv = fresh("subset")
        r = chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        self.assertEqual(r.task_type, "severity_subset_count")
        self.assertIn("MEDIUM: 13", r.answer)
        self.assertIn("LOW: 1", r.answer)
        self.assertNotIn("CRITICAL", r.answer)
        self.assertNotIn("HIGH", r.answer)
        self.assertIn(SCAN_ID, r.answer)
        ctx = run(load_session_context(p, conv))
        self.assertEqual(ctx.get("last_count_scope_severities"), ["MEDIUM", "LOW"])
        self.assertEqual(ctx.get("last_answer_type"), "severity_count_subset")

    def test_correction_reanswers_subset(self):
        p, conv = fresh("subset-corr")
        # Simulate a prior full distribution answer scope, then correction.
        chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        r = chat(p, conv, "yox mən səndən sadəcə medium və low soruşdum")
        self.assertEqual(r.task_type, "severity_subset_count")
        self.assertIn("MEDIUM: 13", r.answer)
        self.assertIn("LOW: 1", r.answer)
        self.assertNotIn("CRITICAL", r.answer)

    def test_bunlar_step_by_step_gives_aggregate_plan_not_selected_finding(self):
        p, conv = fresh("agg")
        chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        r = chat(p, conv, "bunlar haqqında nələr edəbilərəm step by step başa sal")
        self.assertEqual(r.task_type, "aggregate_scope_remediation")
        self.assertIn("MEDIUM və LOW", r.answer)
        self.assertIn("addım-addım plan", r.answer)
        # Must NOT be a single selected credential finding.
        self.assertNotIn("h0.txt", r.answer)
        self.assertNotIn("private_key", r.answer)

    def test_complaint_not_a_finding_reanswers_aggregate(self):
        p, conv = fresh("agg-complaint")
        chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        r = chat(p, conv, "mənə tapıntı göstər demədim e umumiyyətlə nə məsləhət görürsən dedim step by step başa sla")
        self.assertEqual(r.task_type, "aggregate_scope_remediation")
        self.assertIn("konkret tapıntı istəmirdiniz", r.answer)
        self.assertIn("MEDIUM və LOW", r.answer)

    def test_why_misunderstood_explains_route_mistake_no_hallucination(self):
        p, conv = fresh("why")
        chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        r = chat(p, conv, "niyə ilk də başa düşmürsən?")
        self.assertEqual(r.task_type, "why_misunderstood_previous_request")
        self.assertIn("MEDIUM və LOW", r.answer)
        self.assertIn("scope", r.answer.lower())
        self.assertNotIn("Önçük", r.answer)
        self.assertNotIn("önçük", r.answer)


if __name__ == "__main__":
    unittest.main()
