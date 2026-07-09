from __future__ import annotations

import unittest

from backend.copilot.skill_renderers import (
    render_finding_teaching_response,
    render_step_by_step_remediation,
)

_ASCII_AZ_BAD_TOKENS = ("gore", "eded", "tapinti", "istifade", "secilmis", "melumat")

_RAW_SECRET = "sk-live_ABCDEF0123456789abcdef"
_RAW_PRIVATE_KEY = "-----BEGIN PRIVATE KEY-----MIIBVgIBADANBg-----END PRIVATE KEY-----"


def _finding(risk_types, name="finding.txt", severity="HIGH", score=90, **extra):
    item = {"name": name, "severity": severity, "risk_score": score, "risk_types": list(risk_types)}
    item.update(extra)
    return item


class StepByStepRemediationRendererTests(unittest.TestCase):
    def test_secret_type_recommends_rotation_step_by_step(self):
        finding = _finding(["api_key", "private_key", "jwt", "password", "connection_string"], name="keys.env")
        out = render_step_by_step_remediation(finding, "az", scan_id="scan-7")
        lowered = out.lower()
        self.assertTrue("rotate" in lowered or "revoke" in lowered)
        self.assertIn("məhdudlaşdır", out)  # restrict access
        self.assertIn("Addım-addım", out)
        self.assertIn("Yoxlama siyahısı", out)
        self.assertIn("scan-7", out)
        self.assertNotIn(_RAW_SECRET, out)

    def test_email_phone_does_not_recommend_rotation(self):
        finding = _finding(["email", "phone_number"], name="contacts.csv")
        out = render_step_by_step_remediation(finding, "az")
        lowered = out.lower()
        self.assertNotIn("rotate", lowered)
        self.assertNotIn("revoke", lowered)
        self.assertTrue("maskala" in lowered or "minimuma" in lowered)

    def test_credit_card_iban_uses_masking_tokenization(self):
        finding = _finding(["credit_card", "iban"], name="payments.xlsx")
        out = render_step_by_step_remediation(finding, "en")
        lowered = out.lower()
        self.assertTrue("mask" in lowered or "tokenize" in lowered)
        self.assertIn("compliance", lowered)
        self.assertNotIn("rotate", lowered)

    def test_ml_finance_payroll_context_does_not_rotate_secrets(self):
        finding = _finding(["ml_finance_context", "payroll_context"], name="payroll_model.pkl")
        out = render_step_by_step_remediation(finding, "en")
        lowered = out.lower()
        self.assertNotIn("rotate", lowered)
        self.assertTrue("least privilege" in lowered)
        self.assertTrue("access" in lowered)
        self.assertTrue("retention" in lowered or "owner" in lowered)
        self.assertTrue("mask" in lowered or "minimize" in lowered)

    def test_mixed_credential_and_financial_combines_actions(self):
        finding = _finding(["api_key", "credit_card", "iban"], name="mixed.txt")
        out = render_step_by_step_remediation(finding, "en")
        lowered = out.lower()
        self.assertTrue("rotate" in lowered or "revoke" in lowered)
        self.assertTrue("mask" in lowered or "tokenize" in lowered)
        self.assertIn("compliance", lowered)
        # No numbered step repeats twice.
        numbered = [line for line in out.splitlines() if line[:2].strip().rstrip(".").isdigit()]
        bodies = [line.split(".", 1)[1].strip() for line in numbered]
        self.assertEqual(len(bodies), len(set(bodies)))

    def test_unknown_type_is_cautious(self):
        finding = _finding(["unknown_custom_type"], name="mystery.dat")
        out = render_step_by_step_remediation(finding, "en")
        lowered = out.lower()
        self.assertIn("verify", lowered)
        self.assertTrue("minimize" in lowered or "mask" in lowered)
        self.assertIn("re-scan", lowered)
        self.assertNotIn("rotate", lowered)

    def test_azerbaijani_output_uses_proper_letters(self):
        finding = _finding(["secret"], name="app.env")
        out = render_step_by_step_remediation(finding, "az")
        self.assertIn("Addım-addım", out)
        for token in _ASCII_AZ_BAD_TOKENS:
            self.assertNotIn(token, out.lower(), f"ASCII-AZ token leaked: {token}")

    def test_no_raw_secret_leakage(self):
        finding = _finding(
            ["private_key", "api_key"],
            name="leaked.pem",
            sample=_RAW_PRIVATE_KEY,
            value=_RAW_SECRET,
            matched_text=_RAW_SECRET,
        )
        out = render_step_by_step_remediation(finding, "az")
        self.assertNotIn(_RAW_SECRET, out)
        self.assertNotIn("BEGIN PRIVATE KEY", out)
        self.assertNotIn("MIIBVgIBADANBg", out)

    def test_teaching_alias_matches_renderer(self):
        finding = _finding(["email"], name="contacts.csv")
        self.assertEqual(
            render_finding_teaching_response(finding, "az"),
            render_step_by_step_remediation(finding, "az"),
        )

    def test_renderer_handles_nested_item_and_findings_shape(self):
        payload = {
            "item": {
                "name": "server.key",
                "severity": "CRITICAL",
                "risk_score": 98,
                "findings": [{"type": "private_key", "risk": "CRITICAL", "count": 1}],
            },
            "scan_id": "scan-nested",
        }
        out = render_step_by_step_remediation(payload, "en")
        lowered = out.lower()
        self.assertIn("server.key", out)
        self.assertTrue("rotate" in lowered or "revoke" in lowered)
        self.assertIn("scan-nested", out)


if __name__ == "__main__":
    unittest.main()
