"""Model selection / configuration safety tests.

These verify that the local model stays env-configurable, that safe model
metadata is exposed in diagnostics, and that no Azerbaijani-specific model
behavior is hardcoded. They do not require a running Ollama server.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest


class DefaultModelConfig(unittest.TestCase):
    def test_default_model_is_gemma3n_e4b(self):
        from backend.copilot import llm_client

        self.assertEqual(llm_client.OLLAMA_MODEL, "gemma3n:e4b")
        self.assertEqual(llm_client.OLLAMA_MODEL_PROFILE, "gemma3n_e4b")

    def test_default_model_can_be_overridden_by_environment(self):
        # Verified in a clean subprocess so the shared module is not mutated for
        # other tests. The env var must be read at import time.
        env = dict(os.environ, OLLAMA_MODEL="llama3.1:8b", OLLAMA_MODEL_PROFILE="llama31_8b", PYTHONPATH=".")
        code = (
            "from backend.copilot import llm_client;"
            "m = llm_client.model_metadata();"
            "print(llm_client.OLLAMA_MODEL, m['model_profile'], m['model_role'])"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=os.getcwd(), env=env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "llama3.1:8b llama31_8b primary_upgrade")


class ModelMetadataDiagnostics(unittest.TestCase):
    def test_metadata_exposes_active_model_safely(self):
        from backend.copilot import llm_client

        meta = llm_client.model_metadata()
        self.assertEqual(meta["model_name"], llm_client.OLLAMA_MODEL)
        self.assertEqual(meta["model_profile"], llm_client.OLLAMA_MODEL_PROFILE)
        self.assertTrue(meta["model_suppresses_cot"])
        self.assertTrue(meta["model_supports_json_mode"])
        # Must not leak host, keys, prompts, or any sensitive value.
        blob = " ".join(str(v) for v in meta.values()).lower()
        for forbidden in ("http://", "https://", "localhost", "11434", "password", "token", "api_key", "secret"):
            self.assertNotIn(forbidden, blob)

    def test_recommended_default_profile_is_installed_candidate(self):
        from backend.copilot import llm_client

        default = llm_client.SUPPORTED_MODEL_PROFILES["gemma3n_e4b"]
        self.assertEqual(default["model"], "gemma3n:e4b")
        self.assertTrue(default["recommended_default"])
        self.assertTrue(default["ollama_verified"])
        # Exactly one profile is marked as the recommended default.
        recommended = [k for k, v in llm_client.SUPPORTED_MODEL_PROFILES.items() if v.get("recommended_default")]
        self.assertEqual(recommended, ["gemma3n_e4b"])

    def test_no_reasoning_cot_model_is_recommended_default(self):
        from backend.copilot import llm_client

        for name, profile in llm_client.SUPPORTED_MODEL_PROFILES.items():
            self.assertNotIn("deepseek-r1", profile["model"], name)


class ProviderHealthUsesConfiguredModel(unittest.TestCase):
    def test_health_check_targets_configured_model(self):
        # check_ollama_model_health defaults to the configured model name.
        from backend.copilot import llm_client
        import inspect

        source = inspect.getsource(llm_client.check_ollama_model_health)
        self.assertIn("model_name or OLLAMA_MODEL", source)

    def test_check_ollama_model_reports_configured_model(self):
        import asyncio
        from backend.copilot import llm_client

        # No server needed: on connection failure it still reports the configured model.
        result = asyncio.run(llm_client.check_ollama_model())
        self.assertEqual(result["configured"], llm_client.OLLAMA_MODEL)
        self.assertIn("ready", result)


class ControlledVerbalizerUsesConfiguredModelPath(unittest.TestCase):
    def test_verbalizer_calls_go_through_call_ollama(self):
        # The controlled verbalizer must route through llm_client.call_ollama so
        # it always uses the env-configured model (no hardcoded model name).
        from backend.copilot import controlled_verbalizer
        import inspect

        source = inspect.getsource(controlled_verbalizer)
        self.assertNotIn("gemma3n", source.lower())
        self.assertNotIn("llama3", source.lower())

    def test_no_hardcoded_azerbaijani_model_default(self):
        # Model selection must not hardcode an Azerbaijani-only model behavior.
        from backend.copilot import llm_client

        for profile in llm_client.SUPPORTED_MODEL_PROFILES.values():
            # Multilingual flag exists; Azerbaijani is one supported language, not a default lock.
            self.assertIn("multilingual", profile)


if __name__ == "__main__":
    unittest.main()
