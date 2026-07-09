"""Model upgrade decision — config safety tests.

The 2026-07-08 benchmark (docs/model_upgrade_benchmark_report.md) evaluated the
three locally-installed candidates and recommended **keeping gemma3n:e4b as the
primary** (strategy A). These tests lock that decision into config invariants
without requiring a running Ollama server:

- gemma3n:e4b stays the env default and the single recommended default profile.
- llama3.1:8b and phi4-mini remain registered but non-default.
- The model stays env-overridable (no hardcoded model in the verbalizer path).
- No visible-CoT / reasoning model is the recommended default.
"""
from __future__ import annotations

import unittest

from backend.copilot import llm_client


class ModelUpgradeDecision(unittest.TestCase):
    def test_primary_default_stays_gemma3n_e4b(self):
        self.assertEqual(llm_client.OLLAMA_MODEL, "gemma3n:e4b")
        self.assertEqual(llm_client.OLLAMA_MODEL_PROFILE, "gemma3n_e4b")

    def test_all_three_benchmarked_candidates_are_registered(self):
        profiles = llm_client.SUPPORTED_MODEL_PROFILES
        tags = {p["model"] for p in profiles.values()}
        for tag in ("gemma3n:e4b", "llama3.1:8b", "phi4-mini"):
            self.assertIn(tag, tags, f"benchmarked model {tag} must be in the profile registry")

    def test_exactly_one_recommended_default_and_it_is_gemma3n(self):
        profiles = llm_client.SUPPORTED_MODEL_PROFILES
        recommended = [k for k, v in profiles.items() if v.get("recommended_default")]
        self.assertEqual(recommended, ["gemma3n_e4b"])

    def test_llama_and_phi4_are_registered_but_not_default(self):
        profiles = llm_client.SUPPORTED_MODEL_PROFILES
        self.assertFalse(profiles["llama31_8b"]["recommended_default"])
        self.assertFalse(profiles["phi4_mini"]["recommended_default"])
        # phi4-mini is the documented fast-arbiter option in a (deferred) split.
        self.assertEqual(profiles["phi4_mini"]["role"], "fast_arbiter")

    def test_verbalizer_has_no_hardcoded_model(self):
        import inspect
        from backend.copilot import controlled_verbalizer

        source = inspect.getsource(controlled_verbalizer).lower()
        self.assertNotIn("gemma3n", source)
        self.assertNotIn("llama3", source)
        self.assertNotIn("phi4", source)

    def test_no_reasoning_cot_model_recommended(self):
        for name, profile in llm_client.SUPPORTED_MODEL_PROFILES.items():
            if profile.get("recommended_default"):
                self.assertNotIn("deepseek-r1", profile["model"], name)
                self.assertNotIn("-r1", profile["model"], name)


if __name__ == "__main__":
    unittest.main()
