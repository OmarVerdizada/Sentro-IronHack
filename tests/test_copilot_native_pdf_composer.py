"""Scoped Copilot report artifact tests.

The Copilot report response used to carry a ``composer_action`` that the
frontend rendered as an "Open PDF Composer" button. That button was removed
(it only opened the client-side dashboard composer, which is unavailable in the
Copilot chat context and did nothing there). These tests now lock in the
behaviour that survives: every report response produces a correctly-scoped
artifact with an auth-safe signed download link, and scope corrections generate
a fresh, distinct artifact instead of resending the same one.
"""
from __future__ import annotations

import re
import unittest

from backend.copilot.artifacts import create_report_artifact
from tests._repair_harness import SCAN_ID, chat, fresh, principal, setup_tenant

_ARTIFACT_LINK_RE = re.compile(r"/api/v1/copilot/artifacts/[a-f0-9]{32}\?dl_token=[A-Za-z0-9_.-]+")


def _scope(artifact):
    assert artifact is not None, "no artifact on report response"
    scope = artifact.get("scope")
    assert scope is not None, "report artifact carries no scope"
    return scope


def _assert_no_composer_button(response):
    # The removed button/label must not reappear in the answer or metadata.
    assert "composer_action" not in (response.artifact or {}), "composer_action must be removed"
    assert "PDF Composer" not in response.answer, "Copilot answer must not offer a PDF Composer button"


class ScopedReportArtifactTests(unittest.TestCase):
    def test_report_response_is_full_scope_with_download_link(self):
        p, conv = fresh("composer-full")
        r = chat(p, conv, "give me summary pdf report", language="en")
        self.assertEqual(r.task_type, "artifact_create")
        scope = _scope(r.artifact)
        self.assertEqual(scope["kind"], "full")
        # Auth-safe signed download link is present; no composer button.
        self.assertRegex(r.answer, _ARTIFACT_LINK_RE)
        _assert_no_composer_button(r)

    def test_medium_only_scope(self):
        p, conv = fresh("composer-medium")
        r = chat(p, conv, "give me medium alerts summary report", language="en")
        scope = _scope(r.artifact)
        self.assertEqual(scope["kind"], "severity")
        self.assertEqual(scope["severities"], ["MEDIUM"])
        self.assertIn("MEDIUM", scope.get("label", ""))
        _assert_no_composer_button(r)

    def test_high_only_scope(self):
        p, conv = fresh("composer-high")
        r = chat(p, conv, "give me only high alerts pdf", language="en")
        self.assertEqual(_scope(r.artifact)["severities"], ["HIGH"])

    def test_critical_only_scope(self):
        p, conv = fresh("composer-critical")
        r = chat(p, conv, "give me critical alerts pdf report", language="en")
        self.assertEqual(_scope(r.artifact)["severities"], ["CRITICAL"])

    def test_critical_and_high_scope(self):
        p, conv = fresh("composer-crit-high")
        r = chat(p, conv, "give me critical and high pdf report", language="en")
        self.assertEqual(set(_scope(r.artifact)["severities"]), {"CRITICAL", "HIGH"})

    def test_single_finding_scope(self):
        p = principal("composer-single-tenant", "composer-single-v")
        setup_tenant("composer-single-tenant", "composer-single-v")
        artifact = create_report_artifact(
            p, {}, SCAN_ID, None, scope={"kind": "finding", "finding_ref": "h0.txt"}
        )
        scope = _scope(artifact)
        self.assertEqual(scope["kind"], "finding")
        self.assertEqual(scope["finding_ref"], "h0.txt")
        self.assertNotIn("composer_action", artifact)

    def test_scope_present_with_auth_safe_download(self):
        p, conv = fresh("composer-auth")
        r = chat(p, conv, "high alerts pdf report", language="en")
        self.assertEqual(_scope(r.artifact)["severities"], ["HIGH"])
        # Auth-safe signed download still present.
        self.assertIn("dl_token=", r.artifact["download_url"])
        self.assertIn(r.artifact["download_url"], r.answer)

    def test_same_pdf_correction_keeps_scope_and_regenerates_artifact(self):
        p, conv = fresh("composer-same")
        first = chat(p, conv, "give me medium alerts summary report", language="en")
        first_id = first.artifact["artifact_id"]
        self.assertEqual(_scope(first.artifact)["severities"], ["MEDIUM"])

        second = chat(p, conv, "its same pdf", language="en")
        # A fresh artifact, MEDIUM scope preserved, no resend.
        self.assertNotEqual(second.artifact["artifact_id"], first_id)
        self.assertEqual(_scope(second.artifact)["severities"], ["MEDIUM"])

    def test_golden_real_chat_no_resend_each_report_turn(self):
        p, conv = fresh("composer-golden")
        ids = []
        turns = [
            "give me medium alerts summary reports",
            "i need only medium alerts pdf",
            "its same pdf",
            "why u sending same pdf link?",
        ]
        for message in turns:
            r = chat(p, conv, message, language="en")
            if not r.artifact:
                continue
            scope = _scope(r.artifact)
            # Every report turn stays MEDIUM-scoped with a signed link, no button.
            self.assertEqual(scope["severities"], ["MEDIUM"])
            self.assertRegex(r.answer, _ARTIFACT_LINK_RE)
            _assert_no_composer_button(r)
            ids.append(r.artifact["artifact_id"])
        self.assertGreaterEqual(len(ids), 2)
        for earlier, later in zip(ids, ids[1:]):
            self.assertNotEqual(earlier, later, "same artifact resent on a correction turn")


if __name__ == "__main__":
    unittest.main()
