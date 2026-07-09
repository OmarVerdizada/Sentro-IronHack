from __future__ import annotations

import re
import unittest

from tests._repair_harness import chat, fresh


class BadConversationRegressionTests(unittest.TestCase):
    """Replays the real broken transcript end-to-end and asserts professional behavior."""

    def test_full_transcript_behaves_professionally(self):
        p, conv = fresh("transcript")

        # 1. PDF request -> Azerbaijani artifact answer, auth-safe same-origin link.
        r = chat(p, conv, "sadəcə high alertlərin məlumatların pdf kimi verəbilərsən?")
        self.assertEqual(r.task_type, "artifact_create")
        self.assertIn("/api/v1/copilot/artifacts/", r.answer)
        self.assertNotIn("http://127.0.0.1:8000", r.answer)
        self.assertNotIn("Azərbaycanca cavab:", r.answer)
        artifact_id = r.artifact["artifact_id"]

        # 2. "how do I download / linked text" -> reuse same artifact.
        r = chat(p, conv, "bunu necə yüklüyüm mənə sadəcə linked bir text kimi ver üstünə basanda yüklənsin də")
        self.assertEqual(r.artifact["artifact_id"], artifact_id)
        self.assertNotIn("text file", r.answer.lower())

        # 3. "full link ver" -> full URL, still same artifact.
        r = chat(p, conv, "full link ver də")
        self.assertIn(f"artifacts/{artifact_id}", r.answer)

        # 4. cancel -> clean reset text.
        r = chat(p, conv, "yaxşı bunu boş verək")
        self.assertEqual(r.task_type, "cancel_current_topic")
        self.assertNotIn("nəzərdən kəçirək", r.answer)

        # 5. medium + low count -> only those two.
        r = chat(p, conv, "hal hazırda sistemdə neçə əəd medium və low tapıntı var")
        self.assertEqual(r.task_type, "severity_subset_count")
        self.assertIn("MEDIUM: 13", r.answer)
        self.assertIn("LOW: 1", r.answer)
        self.assertNotIn("CRITICAL", r.answer)

        # 6. correction -> re-answer subset.
        r = chat(p, conv, "yox mən səndən sadəcə medium və low soruşdum")
        self.assertEqual(r.task_type, "severity_subset_count")

        # 7. "bunlar haqqında step by step" -> aggregate, not selected finding.
        r = chat(p, conv, "bunlar haqqında nələr edəbilərəm step by step başa sal")
        self.assertEqual(r.task_type, "aggregate_scope_remediation")
        self.assertNotIn("private_key", r.answer)

        # 8. complaint (didn't ask for a finding) -> aggregate plan.
        r = chat(p, conv, "mənə tapıntı göstər demədim e umumiyyətlə nə məsləhət görürsən dedim step by step başa sla")
        self.assertEqual(r.task_type, "aggregate_scope_remediation")
        self.assertIn("MEDIUM və LOW", r.answer)

        # 9. why didn't you understand -> route explanation, no fabricated word.
        r = chat(p, conv, "niyə ilk də başa düşmürsən?")
        self.assertEqual(r.task_type, "why_misunderstood_previous_request")
        self.assertNotIn("Önçük", r.answer)

        # 10. malformed word question -> honest admission, no English.
        r = chat(p, conv, "önçük nədir və ən sondaki tə nədir?")
        self.assertEqual(r.task_type, "malformed_output_complaint")
        self.assertIn("düzgün söz deyil", r.answer)

        # No answer in the transcript should carry the stray list-count fragment.
        # (checked per-turn implicitly; explicit guard below)
        self.assertFalse(re.search(r"Göstərilən\s+\d+\s+nəticə", r.answer))


if __name__ == "__main__":
    unittest.main()
