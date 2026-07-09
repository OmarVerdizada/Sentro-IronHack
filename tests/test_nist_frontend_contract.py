import unittest
import json
from pathlib import Path

from classification.compliance.keyword_library import export_keyword_groups, validate_keyword_import
from classification.compliance.nist_catalog import export_nist_catalog


class NISTFrontendContractTests(unittest.TestCase):
    def test_frontend_lists_nist_framework_and_reads_top_level_rules(self):
        # SENTRO frontend contract: the compliance section and scan selectors
        # must expose all three frameworks and post them with scan payloads.
        app_js = Path("frontend/app.js").read_text(encoding="utf-8")
        index_html = Path("frontend/index.html").read_text(encoding="utf-8")
        styles_css = Path("frontend/styles.css").read_text(encoding="utf-8")

        self.assertIn("nist_sp800_60_enterprise", app_js)
        self.assertIn('id: "gdpr"', app_js)
        self.assertIn('id: "pci_dss"', app_js)
        self.assertIn("readSelectedComplianceFrameworks", app_js)
        self.assertIn("compliance_enabled", app_js)
        self.assertIn("compliance_frameworks", app_js)
        self.assertIn("compliance_summary", app_js)
        self.assertIn("/api/nist/catalog/status", app_js)
        self.assertIn("/api/compliance-keywords", app_js)

        self.assertIn('id="tab-compliance"', index_html)
        self.assertIn('data-compliance-frameworks="file-server"', index_html)
        self.assertIn('data-compliance-frameworks="endpoint"', index_html)
        self.assertIn('id="compliance-enabled"', index_html)
        self.assertIn('id="endpoint-compliance-enabled"', index_html)

        self.assertIn("compliance-framework-card", styles_css)
        self.assertIn("compliance-table", styles_css)

    def test_nist_exports_use_display_name(self):
        filename, _media_type, content = export_keyword_groups("default", "nist_sp800_60_enterprise", fmt="json")
        payload = json.loads(content)

        self.assertEqual(filename, "NIST_keywords_all.json")
        self.assertEqual(payload["framework"], "NIST")
        self.assertEqual(payload["catalog_status"]["framework"], "NIST")
        self.assertTrue(all(group["framework"] == "NIST" for group in payload["groups"]))
        self.assertEqual(validate_keyword_import("default", {"framework": "NIST", "keywords": []})["framework"], "nist_sp800_60_enterprise")

        catalog_filename, _catalog_media_type, catalog_content = export_nist_catalog()
        self.assertTrue(catalog_filename.startswith("NIST_"))
        self.assertNotIn("800_60", catalog_filename)
        self.assertEqual(json.loads(catalog_content)["framework"], "NIST")


if __name__ == "__main__":
    unittest.main()
