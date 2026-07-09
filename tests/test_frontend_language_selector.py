from __future__ import annotations

import re
import unittest
from pathlib import Path


class FrontendLanguageSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = Path("frontend/index.html").read_text(encoding="utf-8")
        cls.app = Path("frontend/app.js").read_text(encoding="utf-8")
        cls.css = Path("frontend/styles.css").read_text(encoding="utf-8")

    def test_language_selector_removed_from_header(self):
        # The visible dropdown was removed in the compact-controls pass.
        self.assertNotIn('id="copilot-language-select"', self.index)
        self.assertNotIn("copilot-language-selector", self.index)

    def test_chat_payload_does_not_force_language(self):
        # The SENTRO frontend intentionally omits selected_language so the
        # backend auto-detects the language of each message.
        payload_block = re.search(
            r"const payload = \{ message[\s\S]+?api\(\"/api/v1/copilot/chat\", payload",
            self.app,
        )
        self.assertIsNotNone(payload_block)
        self.assertNotIn('selected_language: "az"', payload_block.group(0))
        self.assertNotIn("'az'", payload_block.group(0))

    def test_no_persisted_language_override(self):
        # No selector and no stored language override anywhere in the app.
        self.assertNotRegex(self.app, r"localStorage\.getItem\([^)]*language")
        self.assertNotRegex(self.app, r"sessionStorage\.getItem\([^)]*language")


if __name__ == "__main__":
    unittest.main()
