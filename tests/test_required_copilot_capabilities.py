from __future__ import annotations

import unittest

from backend.copilot.answer_validator import validate_contract_answer
from backend.copilot.intent_router import IntentRoute, route_message
from backend.copilot.masking import mask_sensitive_text
from backend.copilot.structured_queries import count_findings, filter_findings


SCAN = {
    "scan_id": "required-capabilities-scan",
    "files": [
        {
            "name": "alpha.env",
            "findings": [{"type": "api_key"}],
            "risk": {"level": "CRITICAL", "score": 99},
        },
        {
            "name": "beta.yaml",
            "findings": [{"type": "private_key"}],
            "risk": {"level": "CRITICAL", "score": 95},
        },
        {
            "name": "gamma.json",
            "findings": [{"type": "pii"}],
            "risk": {"level": "HIGH", "score": 80},
        },
    ],
}


class RequiredCopilotCapabilitiesTests(unittest.TestCase):
    def test_router_gates_non_dspm_messages(self):
        for message in ("how are u", "what can you do", "wrong answer"):
            route = route_message(message)
            self.assertFalse(route.retrieval_allowed, message)
            self.assertFalse(route.provider_allowed, message)

    def test_router_uses_current_message_language_and_explicit_lock(self):
        self.assertEqual(route_message("what should I do now?").language, "en")
        locked = route_message("give me last 5 critical alerts", {"language_preference_locked": "az"})
        self.assertEqual(locked.language, "az")
        self.assertEqual(locked.intent, "filter_findings")

    def test_structured_count_does_not_return_finding_details(self):
        payload = count_findings(SCAN, severity="CRITICAL")
        self.assertEqual(payload["count"], 2)
        self.assertNotIn("items", payload)
        answer = "Available DSPM data shows 2 CRITICAL matching findings."
        validation = validate_contract_answer(IntentRoute("count_findings", "en"), answer, payload)
        self.assertTrue(validation.ok, validation.errors)

    def test_structured_filter_returns_bounded_sorted_items(self):
        payload = filter_findings(SCAN, severity="CRITICAL", limit=1)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["returned"], 1)
        self.assertEqual(payload["items"][0]["name"], "alpha.env")

    def test_masking_blocks_common_sensitive_values(self):
        text = "email user@example.com password=Secret123 token=abcd1234abcd1234abcd1234"
        masked = mask_sensitive_text(text)
        self.assertNotIn("user@example.com", masked)
        self.assertNotIn("Secret123", masked)
        self.assertNotIn("abcd1234abcd1234abcd1234", masked)


if __name__ == "__main__":
    unittest.main()
