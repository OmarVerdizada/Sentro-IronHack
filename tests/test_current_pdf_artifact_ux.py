from __future__ import annotations

import re
import unittest

from backend.copilot.artifacts import artifact_file
from tests._repair_harness import SCAN_ID, chat, fresh, load_session_context, run

# Every chat answer carrying a generated report link must use this exact
# authenticated, tokenized shape -- never a bare "/dashboard#" fallback with
# no artifact reference.
_ARTIFACT_LINK_RE = re.compile(r"/api/v1/copilot/artifacts/[a-f0-9]{32}\?dl_token=")


class PdfArtifactUxTests(unittest.TestCase):
    def test_create_pdf_is_azerbaijani_with_full_clickable_url(self):
        p, conv = fresh("pdf-create")
        r = chat(p, conv, "sadəcə high alertlərin məlumatların pdf kimi verəbilərsən?")
        self.assertEqual(r.task_type, "artifact_create")
        self.assertEqual(r.language, "az")
        self.assertIn("PDF hazırdır", r.answer)
        # Same-origin relative link: the authenticated UI downloads it with
        # auth headers; a raw absolute 127.0.0.1 link would 401 in a new tab.
        self.assertIn("/api/v1/copilot/artifacts/", r.answer)
        self.assertNotIn("http://127.0.0.1:8000", r.answer)
        # Markdown clickable link with the pdf filename.
        self.assertRegex(r.answer, r"\[dspm_report_.*\.pdf\]\(/api/v1/copilot/artifacts/")
        self.assertIn(SCAN_ID, r.answer)
        self.assertIn("Filtr: HIGH", r.answer)
        # No English prefix / boilerplate.
        self.assertNotIn("Azərbaycanca cavab:", r.answer)
        self.assertNotIn("Report artifact is ready", r.answer)
        self.assertIsNotNone(r.artifact)

    def test_link_kimi_ver_reuses_previous_artifact(self):
        p, conv = fresh("pdf-reuse")
        first = chat(p, conv, "high alertlərin pdf-ni ver")
        first_id = first.artifact["artifact_id"]
        second = chat(p, conv, "bunu necə yüklüyüm mənə sadəcə linked bir text kimi ver üstünə basanda yüklənsin də")
        self.assertEqual(second.task_type, "artifact_link")
        self.assertEqual(second.artifact["artifact_id"], first_id)  # no new artifact created
        self.assertIn("/api/v1/copilot/artifacts/", second.answer)
        self.assertNotIn("http://127.0.0.1:8000", second.answer)

    def test_full_link_ver_returns_usable_artifact_url(self):
        p, conv = fresh("pdf-full")
        first = chat(p, conv, "pdf hazırla")
        first_id = first.artifact["artifact_id"]
        r = chat(p, conv, "full link ver də")
        self.assertEqual(r.task_type, "artifact_link")
        self.assertIn(f"/api/v1/copilot/artifacts/{first_id}", r.answer)

    def test_bos_verek_clears_active_artifact_context(self):
        p, conv = fresh("pdf-cancel")
        chat(p, conv, "pdf hazırla")
        ctx_before = run(load_session_context(p, conv))
        self.assertIn("latest_artifact", ctx_before)
        r = chat(p, conv, "yaxşı bunu boş verək")
        self.assertEqual(r.task_type, "cancel_current_topic")
        self.assertIn("kənara qoyuram", r.answer)
        ctx_after = run(load_session_context(p, conv))
        self.assertNotIn("latest_artifact", ctx_after)
        self.assertNotIn("last_artifact_id", ctx_after)

    def test_no_artifact_link_request_does_not_fabricate(self):
        p, conv = fresh("pdf-none")
        # Asking for a link with no artifact yet should not claim one exists.
        r = chat(p, conv, "linki göstər")
        self.assertNotEqual(r.task_type, "artifact_link")

    def test_different_severity_filters_create_distinct_artifacts_with_distinct_content(self):
        p, conv = fresh("pdf-filter-distinct")
        high = chat(p, conv, "high alertlərin pdf-ni ver")
        self.assertEqual(high.task_type, "artifact_create")
        self.assertIn("Filtr: HIGH", high.answer)
        high_id = high.artifact["artifact_id"]

        medium = chat(p, conv, "medium alertlərin pdf-ni ver")
        self.assertEqual(medium.task_type, "artifact_create")
        self.assertIn("Filtr: MEDIUM", medium.answer)
        medium_id = medium.artifact["artifact_id"]

        # A different requested filter must never reuse the previous artifact.
        self.assertNotEqual(high_id, medium_id)

        high_stored = artifact_file(p, high_id, format="html")
        medium_stored = artifact_file(p, medium_id, format="html")
        self.assertIsNotNone(high_stored)
        self.assertIsNotNone(medium_stored)
        high_body = high_stored[0].read_text(encoding="utf-8")
        medium_body = medium_stored[0].read_text(encoding="utf-8")

        # The HIGH-filtered PDF only lists the HIGH-severity file, the
        # MEDIUM-filtered PDF only lists MEDIUM-severity files.
        self.assertIn("h0.txt", high_body)
        self.assertNotIn("m0.txt", high_body)
        self.assertIn("m0.txt", medium_body)
        self.assertNotIn("h0.txt", medium_body)
        self.assertNotEqual(high_body, medium_body)

    def test_report_links_always_use_artifact_dl_token_shape(self):
        p, conv = fresh("pdf-link-shape")
        turns = [
            chat(p, conv, "high alertlərin pdf-ni ver"),
            chat(p, conv, "medium alertlərin pdf-ni ver"),
            chat(p, conv, "full link ver də"),
        ]
        for r in turns:
            if r.artifact:
                self.assertRegex(r.answer, _ARTIFACT_LINK_RE)
                self.assertNotIn("/dashboard#", r.answer)
                self.assertNotIn("http://127.0.0.1:8000", r.answer)


if __name__ == "__main__":
    unittest.main()
