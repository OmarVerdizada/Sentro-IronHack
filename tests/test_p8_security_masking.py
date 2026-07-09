"""P8 local-security hardening: secret/token redaction coverage.

These lock in that JWTs and AWS access keys embedded in text that could reach a
chat answer, log line, audit record, or provider prompt are masked, in addition
to the pre-existing email/password/private-key/bearer/local-path coverage.
"""

import unittest

from backend.copilot.masking import mask_sensitive_text


# A syntactically valid JWT (header.payload.signature); not a real credential.
_SAMPLE_JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIn0"
    ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
)


class TestSecretMasking(unittest.TestCase):
    def test_bare_jwt_is_masked(self):
        masked = mask_sensitive_text(f"the config file contains {_SAMPLE_JWT} inline")
        self.assertNotIn(_SAMPLE_JWT, masked)
        self.assertIn("[JWT_MASKED]", masked)

    def test_jwt_inside_finding_content_is_masked(self):
        # Simulates a JWT sitting inside scanned data / a finding preview that
        # would otherwise be echoed verbatim into a report or chat answer.
        finding_preview = f"Detected token in app.env: JWT_SECRET {_SAMPLE_JWT}"
        masked = mask_sensitive_text(finding_preview)
        self.assertNotIn(_SAMPLE_JWT, masked)

    def test_aws_access_key_is_masked(self):
        masked = mask_sensitive_text("AWS_ACCESS_KEY_ID AKIAIOSFODNN7EXAMPLE was found")
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", masked)
        self.assertIn("[KEY_MASKED]", masked)

    def test_pre_existing_coverage_still_works(self):
        text = "email user@example.com password=Secret123 token=abcd1234abcd1234abcd1234"
        masked = mask_sensitive_text(text)
        self.assertNotIn("user@example.com", masked)
        self.assertNotIn("Secret123", masked)
        self.assertNotIn("abcd1234abcd1234abcd1234", masked)

    def test_non_secret_text_is_untouched(self):
        text = "The latest scan has 3 CRITICAL findings. Scan: scan-001"
        self.assertEqual(mask_sensitive_text(text), text)


if __name__ == "__main__":
    unittest.main()
