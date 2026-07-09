from __future__ import annotations

import unittest

from tests.golden.harness import GoldenTurn, run_golden_transcript


class GoldenTranscriptHarnessTests(unittest.TestCase):
    def test_harness_runs_shared_conversation_and_validates_metadata(self):
        result = run_golden_transcript(
            self,
            "harness-basic",
            [
                GoldenTurn(
                    user="salam",
                    expected_contains=["Salam"],
                    expected_provider_call_count=0,
                    expected_translator_called=False,
                    expected_language="az",
                ),
                GoldenTurn(
                    user="nələr edəbilirsən?",
                    expected_contains=["finding"],
                    expected_provider_call_count=0,
                    expected_translator_called=False,
                    expected_language="az",
                ),
            ],
            language="az",
        )

        self.assertEqual(len(result.turns), 2)
        self.assertEqual(result.turns[0].response.conversation_id, result.turns[1].response.conversation_id)
        self.assertEqual(result.turns[0].audit.get("provider_call_count"), 0)
        self.assertEqual(result.turns[1].audit.get("provider_call_count"), 0)


if __name__ == "__main__":
    unittest.main()
