from __future__ import annotations

import unittest


def _report(scan_id: str, names: list[tuple[str, str, int, str]]):
    return {
        "scan_id": scan_id,
        "timestamp": "2026-07-01T00:00:00+00:00",
        "files": [
            {
                "name": name,
                "path": f"C:/sensitive/{name}",
                "findings": [{"type": finding_type, "risk": severity, "count": 1}],
                "risk": {
                    "level": severity,
                    "score": score,
                    "reasons": [finding_type],
                    "remediation": {"actions": ["Rotate or restrict access"]},
                },
            }
            for name, severity, score, finding_type in names
        ],
    }


class CopilotIntentRouterTests(unittest.TestCase):
    def test_english_input_gets_english_response_language(self):
        from backend.copilot.intent_router import route_message

        route = route_message("Give me top 5 critical alert")

        self.assertEqual(route.language, "en")
        self.assertEqual(route.intent, "filter_findings")
        self.assertTrue(route.needs_structured_query)
        self.assertFalse(route.retrieval_allowed)
        self.assertFalse(route.provider_allowed)
        self.assertEqual(route.entities["severity"], "CRITICAL")
        self.assertEqual(route.entities["limit"], 5)

    def test_explicit_english_override(self):
        from backend.copilot.intent_router import route_message

        route = route_message("Answer in English: give me top 5 critical alert")

        self.assertEqual(route.language, "en")
        self.assertEqual(route.intent, "filter_findings")

    def test_non_dspm_routes_do_not_allow_tools_or_provider(self):
        from backend.copilot.intent_router import route_message

        examples = {
            "salam": "greeting",
            "what can you do": "capability",
            "məncə sən dediklərimi yaxşı anlayabilmirsən": "complaint",
            "you are broken": "complaint",
            "this is wrong": "correction",
        }

        for message, expected_intent in examples.items():
            with self.subTest(message=message):
                route = route_message(message)
                self.assertEqual(route.intent, expected_intent)
                self.assertFalse(route.needs_structured_query)
                self.assertFalse(route.retrieval_allowed)
                self.assertFalse(route.provider_allowed)
        self.assertEqual(route_message("salam").language, "az")
        self.assertEqual(route_message("what can you do").language, "en")

    def test_structured_and_followup_routes(self):
        from backend.copilot.intent_router import route_message

        cases = {
            "Son scanda tapılan critical alertlərin sayın ver": ("count_findings", "CRITICAL"),
            "how many medium findings": ("count_findings", "MEDIUM"),
            "show high risk assets": ("filter_findings", "HIGH"),
            "compare with previous scan": ("compare_findings", None),
            "give remediation": ("remediation", None),
            "compliance report": ("compliance", None),
            "export this as PDF": ("report_export", None),
            "bunu izah et": ("clarification_followup", None),
        }

        for message, expected in cases.items():
            with self.subTest(message=message):
                route = route_message(message)
                self.assertEqual((route.intent, route.entities.get("severity")), expected)


class CopilotStructuredQueryTests(unittest.TestCase):
    def test_count_findings_comes_from_scan_data(self):
        from backend.copilot.structured_queries import count_findings

        report = _report(
            "scan-1",
            [
                ("a.env", "CRITICAL", 99, "api_key"),
                ("b.yaml", "MEDIUM", 55, "pii"),
                ("c.json", "MEDIUM", 45, "secret"),
            ],
        )

        self.assertEqual(count_findings(report, severity="MEDIUM")["count"], 2)
        self.assertEqual(count_findings(report, severity="CRITICAL")["count"], 1)

    def test_filter_findings_is_sorted_and_bounded(self):
        from backend.copilot.structured_queries import filter_findings

        report = _report(
            "scan-1",
            [
                ("low.txt", "LOW", 10, "pii"),
                ("high.json", "HIGH", 80, "secret"),
                ("critical.env", "CRITICAL", 95, "api_key"),
                ("critical-2.env", "CRITICAL", 99, "token"),
            ],
        )

        result = filter_findings(report, severity="CRITICAL", limit=1)

        self.assertEqual(result["count"], 2)
        self.assertEqual(result["returned"], 1)
        self.assertEqual(result["items"][0]["name"], "critical-2.env")
        self.assertEqual(result["items"][0]["risk_score"], 99)

    def test_compare_findings_is_deterministic(self):
        from backend.copilot.structured_queries import compare_findings

        previous = _report("scan-old", [("old.env", "CRITICAL", 80, "secret"), ("same.env", "HIGH", 70, "pii")])
        current = _report("scan-new", [("new.env", "CRITICAL", 90, "api_key"), ("same.env", "HIGH", 75, "pii")])

        result = compare_findings(current, previous)

        self.assertEqual(result["added"], ["new.env"])
        self.assertEqual(result["resolved"], ["old.env"])
        self.assertEqual(result["persisting"], ["same.env"])


class CopilotValidationAndMaskingTests(unittest.TestCase):
    def test_masks_sensitive_values(self):
        from backend.copilot.masking import mask_sensitive_text

        text = "Email admin@example.com password=OpenSesame token=abc123456789 API_KEY=sk-live-1234567890 private_key=-----BEGIN PRIVATE KEY-----"
        masked = mask_sensitive_text(text)

        self.assertNotIn("admin@example.com", masked)
        self.assertNotIn("OpenSesame", masked)
        self.assertNotIn("abc123456789", masked)
        self.assertNotIn("sk-live-1234567890", masked)
        self.assertNotIn("BEGIN PRIVATE KEY", masked)

    def test_capability_answer_comes_from_registry(self):
        from backend.copilot.capability_registry import render_capabilities

        # Default is a concise positive answer (no supported/unsupported sections).
        answer = render_capabilities("az")
        self.assertIn("bilərəm", answer)
        self.assertNotIn("Dəstəklənmir", answer)

        # The verbose supported/unsupported breakdown is only for limitation queries.
        verbose = render_capabilities("az", include_limitations=True)
        self.assertIn("Dəstəklənir", verbose)
        self.assertIn("Dəstəklənmir", verbose)
        self.assertIn("scan", answer)

    def test_validator_blocks_bad_contract_answers(self):
        from backend.copilot.answer_validator import safe_fallback_for_route, validate_contract_answer
        from backend.copilot.intent_router import route_message

        count_route = route_message("how many medium findings")
        invalid_count = validate_contract_answer(
            count_route,
            "There are 2 medium findings: random-a.env and random-b.env",
            {"count": 2, "items": []},
        )
        self.assertFalse(invalid_count.ok)

        complaint_route = route_message("wrong answer")
        invalid_complaint = validate_contract_answer(
            complaint_route,
            "critical.env is a critical finding you should fix.",
            None,
        )
        self.assertFalse(invalid_complaint.ok)

        fallback = safe_fallback_for_route(complaint_route)
        self.assertIn("right to flag", fallback)
        self.assertNotIn("critical.env", fallback)


if __name__ == "__main__":
    unittest.main()
