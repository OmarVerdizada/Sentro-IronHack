from __future__ import annotations

import unittest

from backend.copilot.remediation_policy import (
    build_remediation_steps_for_types,
    categorize_risk_types,
    has_credential_type,
    remediation_checklist,
    short_recommendation_for_types,
)


def _joined(risk_types, language="en"):
    return " ".join(build_remediation_steps_for_types(risk_types, language)).lower()


class RemediationTypeMappingTests(unittest.TestCase):
    def test_credential_types_map_to_rotation(self):
        for rt in ("private_key", "api_key", "jwt", "password", "connection_string"):
            self.assertEqual(categorize_risk_types([rt]), ["credential"], rt)
            self.assertTrue(has_credential_type([rt]), rt)
            steps = _joined([rt])
            self.assertTrue("rotate" in steps or "revoke" in steps, rt)

    def test_personal_types_do_not_rotate(self):
        for rt in ("email", "phone_number"):
            self.assertEqual(categorize_risk_types([rt]), ["personal"], rt)
            self.assertFalse(has_credential_type([rt]), rt)
            steps = _joined([rt])
            self.assertNotIn("rotate", steps)
            self.assertNotIn("revoke", steps)
            self.assertTrue("mask" in steps or "minimize" in steps, rt)

    def test_financial_types_use_masking_tokenization(self):
        for rt in ("credit_card", "iban"):
            self.assertEqual(categorize_risk_types([rt]), ["financial"], rt)
            steps = _joined([rt])
            self.assertTrue("mask" in steps or "tokenize" in steps, rt)
            self.assertIn("compliance", steps)
            self.assertNotIn("rotate", steps)

    def test_context_types_do_not_rotate_secrets(self):
        for rt in ("ml_finance_context", "payroll_context", "ml_hr_context"):
            self.assertEqual(categorize_risk_types([rt]), ["context"], rt)
            steps = _joined([rt])
            self.assertNotIn("rotate", steps)
            self.assertTrue("least privilege" in steps or "retention" in steps or "owner" in steps, rt)

    def test_confidential_types_use_classification_dlp(self):
        steps = _joined(["confidential_keyword"])
        self.assertIn("classification", steps.replace("classification", "classification"))
        self.assertTrue("dlp" in steps or "label" in steps)
        self.assertNotIn("rotate", steps)

    def test_mixed_credential_and_financial_combine_and_dedupe(self):
        risk_types = ["api_key", "credit_card", "iban"]
        self.assertEqual(categorize_risk_types(risk_types), ["credential", "financial"])
        steps = build_remediation_steps_for_types(risk_types, "en")
        joined = " ".join(steps).lower()
        self.assertTrue("rotate" in joined or "revoke" in joined)
        self.assertTrue("mask" in joined or "tokenize" in joined)
        self.assertIn("compliance", joined)
        # Deduplicated: no step string appears twice.
        self.assertEqual(len(steps), len(set(steps)))

    def test_unknown_type_is_cautious(self):
        self.assertEqual(categorize_risk_types(["unknown_custom_type"]), ["unknown"])
        steps = _joined(["unknown_custom_type"])
        self.assertTrue("verify" in steps or "data type" in steps)
        self.assertTrue("minimize" in steps or "mask" in steps)
        self.assertIn("re-scan", steps)
        self.assertNotIn("rotate", steps)

    def test_empty_risk_types_is_unknown(self):
        self.assertEqual(categorize_risk_types([]), ["unknown"])
        self.assertFalse(has_credential_type([]))

    def test_checklist_credential_item_only_when_credential(self):
        cred = " ".join(remediation_checklist(["api_key"], "en")).lower()
        self.assertIn("credential", cred)
        personal = " ".join(remediation_checklist(["email"], "en")).lower()
        self.assertNotIn("credential", personal)

    def test_short_recommendation_is_type_aware(self):
        self.assertIn("rotate", short_recommendation_for_types(["api_key"], "en").lower())
        self.assertNotIn("rotate", short_recommendation_for_types(["email"], "en").lower())
        self.assertNotIn("rotate", short_recommendation_for_types(["ml_finance_context"], "en").lower())


if __name__ == "__main__":
    unittest.main()
