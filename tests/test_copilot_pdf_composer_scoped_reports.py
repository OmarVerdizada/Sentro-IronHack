"""Scoped PDF Composer report regression tests.

Covers the real broken chat where the Copilot returned the same unfiltered
scan-summary PDF for different severity asks and for scope corrections. The
Copilot report must:

* be scoped (MEDIUM-only, HIGH-only, CRITICAL+HIGH, single finding),
* follow the dashboard PDF Composer structure (not a flat text scan summary),
* regenerate a distinct artifact on a scope change or a "same pdf" correction,
* and always return an auth-safe, non-truncated artifact link.
"""
from __future__ import annotations

import re
import unittest

from backend.copilot.artifacts import artifact_file, create_report_artifact
from tests._repair_harness import SCAN_ID, chat, fresh, principal, setup_tenant

# Auth-safe, tokenized artifact link shape — never a "/dashboard#" or bare link.
_ARTIFACT_LINK_RE = re.compile(r"/api/v1/copilot/artifacts/[a-f0-9]{32}\?dl_token=[A-Za-z0-9_.-]+")

# The Composer report sections that must appear (mirrors buildExecutiveReportHtml).
_COMPOSER_SECTIONS = (
    "DSPM Assessment Report",
    "Executive summary",
    "Risk posture",
    "Risk distribution",
    "Detection signals",
    "Recommended remediation plan",
    "Priority file queue",
    "Full evidence register",
)


def _html_of(p, artifact_id):
    stored = artifact_file(p, artifact_id, format="html")
    assert stored is not None, "artifact html missing"
    return stored[0].read_text(encoding="utf-8")


def _pdf_bytes_of(p, artifact_id):
    stored = artifact_file(p, artifact_id, format="pdf")
    assert stored is not None, "artifact pdf missing"
    return stored[0].read_bytes()


class ScopedComposerReportTests(unittest.TestCase):
    def test_medium_only_report_excludes_other_severities(self):
        p, conv = fresh("pdf-medium")
        r = chat(p, conv, "give me medium alerts summary report", language="en")
        self.assertEqual(r.task_type, "artifact_create")
        self.assertEqual(r.artifact["scope"]["kind"], "severity")
        self.assertEqual(r.artifact["scope"]["severities"], ["MEDIUM"])
        html = _html_of(p, r.artifact["artifact_id"])
        self.assertIn("m0.txt", html)          # a medium file
        self.assertNotIn("h0.txt", html)       # the high file must be excluded
        self.assertNotIn("l0.txt", html)       # the low file must be excluded

    def test_high_only_report_scope(self):
        p, conv = fresh("pdf-high")
        r = chat(p, conv, "only high alerts pdf", language="en")
        self.assertEqual(r.task_type, "artifact_create")
        self.assertEqual(r.artifact["scope"]["severities"], ["HIGH"])
        html = _html_of(p, r.artifact["artifact_id"])
        self.assertIn("h0.txt", html)
        self.assertNotIn("m0.txt", html)
        self.assertNotIn("l0.txt", html)

    def test_critical_and_high_combined_report_scope(self):
        p, conv = fresh("pdf-crit-high")
        r = chat(p, conv, "critical and high summary pdf", language="en")
        self.assertEqual(r.task_type, "artifact_create")
        self.assertEqual(set(r.artifact["scope"]["severities"]), {"CRITICAL", "HIGH"})
        html = _html_of(p, r.artifact["artifact_id"])
        self.assertIn("h0.txt", html)          # the high file is in combined scope
        self.assertNotIn("m0.txt", html)       # medium excluded
        self.assertNotIn("l0.txt", html)       # low excluded

    def test_single_finding_report_is_scoped_to_that_item(self):
        p = principal("pdf-single-tenant", "pdf-single-v")
        setup_tenant("pdf-single-tenant", "pdf-single-v")
        artifact = create_report_artifact(
            p, {}, SCAN_ID, None, scope={"kind": "finding", "finding_ref": "h0.txt"}
        )
        self.assertEqual(artifact["scope"]["kind"], "finding")
        stored = artifact_file(p, artifact["artifact_id"], format="html")
        html = stored[0].read_text(encoding="utf-8")
        self.assertIn("h0.txt", html)
        self.assertNotIn("m0.txt", html)
        self.assertNotIn("l0.txt", html)

    def test_report_uses_composer_structure_not_plain_text(self):
        p, conv = fresh("pdf-structure")
        r = chat(p, conv, "medium alerts pdf report", language="en")
        html = _html_of(p, r.artifact["artifact_id"])
        for section in _COMPOSER_SECTIONS:
            self.assertIn(section, html, f"missing Composer section: {section}")
        # The old flat plain-text scan-summary body must be gone.
        self.assertNotIn("Scan summary:", html)
        pdf = _pdf_bytes_of(p, r.artifact["artifact_id"])
        self.assertIn(b"Executive summary", pdf)
        self.assertIn(b"Recommended remediation plan", pdf)
        self.assertNotIn(b"Scan summary:", pdf)

    def test_report_link_is_auth_safe_and_not_truncated(self):
        p, conv = fresh("pdf-link")
        r = chat(p, conv, "high alerts pdf report", language="en")
        self.assertRegex(r.answer, _ARTIFACT_LINK_RE)
        self.assertNotIn("/dashboard#", r.answer)
        self.assertNotIn("http://127.0.0.1:8000", r.answer)
        self.assertIn("dl_token=", r.artifact["download_url"])
        # Not partial/truncated: the answer link matches the artifact download_url.
        self.assertIn(r.artifact["download_url"], r.answer)


class ScopeCorrectionTests(unittest.TestCase):
    def test_same_pdf_correction_regenerates_and_preserves_medium_scope(self):
        p, conv = fresh("pdf-same-correction")
        first = chat(p, conv, "give me medium alerts summary report", language="en")
        first_id = first.artifact["artifact_id"]
        self.assertEqual(first.artifact["scope"]["severities"], ["MEDIUM"])

        second = chat(p, conv, "its same pdf", language="en")
        self.assertEqual(second.task_type, "artifact_create")
        # A fresh, distinct artifact — never the same PDF resent.
        self.assertNotEqual(second.artifact["artifact_id"], first_id)
        # Scope of the correction is preserved as MEDIUM.
        self.assertEqual(second.artifact["scope"]["severities"], ["MEDIUM"])
        html = _html_of(p, second.artifact["artifact_id"])
        self.assertIn("m0.txt", html)
        self.assertNotIn("h0.txt", html)

    def test_scope_clarification_i_need_only_medium(self):
        p, conv = fresh("pdf-clarify")
        first = chat(p, conv, "give me summary reports pdf", language="en")
        first_id = first.artifact["artifact_id"]
        second = chat(p, conv, "its about scan summary i need only medium alerts pdf", language="en")
        self.assertEqual(second.task_type, "artifact_create")
        self.assertNotEqual(second.artifact["artifact_id"], first_id)
        self.assertEqual(second.artifact["scope"]["severities"], ["MEDIUM"])

    def test_golden_real_chat_regression_distinct_scoped_links(self):
        """Replay the broken transcript: every report ask gets a distinct,
        correctly-scoped, auth-safe link — never the same PDF resent."""
        p, conv = fresh("pdf-golden")
        seen_links = []
        seen_ids = []
        turns = [
            "give me medium alerts summary reports",
            "its about scan summary i need only medium alerts pdf",
            "its same pdf",
            "why u sending same pdf link?",
        ]
        for message in turns:
            r = chat(p, conv, message, language="en")
            if not r.artifact:
                continue
            # Auth-safe, non-truncated link on every report turn.
            self.assertRegex(r.answer, _ARTIFACT_LINK_RE)
            self.assertNotIn("/dashboard#", r.answer)
            # MEDIUM scope preserved across the whole correction thread.
            self.assertEqual(r.artifact["scope"]["severities"], ["MEDIUM"])
            seen_ids.append(r.artifact["artifact_id"])
            seen_links.append(r.answer.strip())
        # At least two report turns fired, and no two consecutive turns resent
        # the identical artifact id (no "same pdf" bug).
        self.assertGreaterEqual(len(seen_ids), 2)
        for earlier, later in zip(seen_ids, seen_ids[1:]):
            self.assertNotEqual(earlier, later, "same artifact resent on a correction turn")


if __name__ == "__main__":
    unittest.main()
