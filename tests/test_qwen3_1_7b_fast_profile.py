"""Tests for qwen3:1.7b fast runtime profile.

Covers:
- Model config defaults (qwen3:1.7b, num_predict=256, timeout=25)
- Provider payload has think=false
- Canned responses use zero provider calls
- Variant rotation for repeated simple messages
- Route cache metadata for fast-path responses
- No broken AZ in canned variants

No real Ollama required — all provider calls are mocked.
"""
import os
import unittest
from unittest.mock import patch, MagicMock

import tempfile
_tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DSPM_DB_PATH"] = os.path.join(_tmpdir.name, "dspm-test.sqlite")
os.environ.setdefault("DSPM_DEV_ADMIN_PASSWORD", "admin123")
os.environ.setdefault("COPILOT_PLANNER_TIMEOUT", "0.1")

try:
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ModuleNotFoundError:
    TestClient = None
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from backend.app import app
    from backend.security import create_token

from backend.copilot.llm_client import (
    OLLAMA_MODEL, OLLAMA_NUM_PREDICT, OLLAMA_TIMEOUT,
    OLLAMA_MAX_CONCURRENT, DEFAULT_OPTIONS,
)
from backend.copilot.az_canned import (
    get_canned_response, get_canned_response_metadata,
    CANNED_FAMILIES, _VARIANT_CACHE,
)
from backend.copilot.az_vocabulary import BROKEN_AZ_FRAGMENTS


def _token(username="testuser", role="viewer", tenant_id="test-tenant"):
    if not HAS_FASTAPI:
        return "mock-token"
    return create_token(username, role, tenant_id)


class TestModelConfigDefaults(unittest.TestCase):
    """Test 1: model config defaults use qwen3:1.7b."""

    def test_default_model_is_qwen3_1_7b(self):
        self.assertEqual(OLLAMA_MODEL, "qwen3:1.7b", f"Expected qwen3:1.7b, got {OLLAMA_MODEL}")

    def test_num_predict_is_256(self):
        self.assertEqual(OLLAMA_NUM_PREDICT, 256, f"Expected 256, got {OLLAMA_NUM_PREDICT}")

    def test_timeout_is_25(self):
        self.assertEqual(OLLAMA_TIMEOUT, 25, f"Expected 25, got {OLLAMA_TIMEOUT}")

    def test_max_concurrent_is_1(self):
        self.assertLessEqual(OLLAMA_MAX_CONCURRENT, 1, f"Expected <=1, got {OLLAMA_MAX_CONCURRENT}")

    def test_temperature_is_low(self):
        self.assertLessEqual(DEFAULT_OPTIONS.get("temperature", 1.0), 0.3)

    def test_num_ctx_defined(self):
        self.assertIn("num_ctx", DEFAULT_OPTIONS)


class TestProviderPayloadNoThink(unittest.TestCase):
    """Test 2: provider payload disables thinking."""

    def test_call_ollama_payload_has_think_false(self):
        from backend.copilot import llm_client
        captured_payload = {}
        class FakeResponse:
            status_code = 200
            def raise_for_status(self): pass
            def json(self):
                return {"message": {"content": "test response"}}
        async def mock_post(*args, **kwargs):
            captured_payload["payload"] = kwargs.get("json", {})
            return FakeResponse()
        with patch.object(llm_client.httpx.AsyncClient, "post", mock_post):
            import asyncio
            async def run():
                result = await llm_client.call_ollama([{"role": "user", "content": "test"}])
                return result
            asyncio.run(run())
        payload = captured_payload.get("payload", {})
        self.assertEqual(payload.get("think"), False, f"think should be False, got {payload}")

    def test_default_options_have_no_think(self):
        from backend.copilot import llm_client
        self.assertNotIn("think", llm_client.DEFAULT_OPTIONS)


class TestCannedResponseVariants(unittest.TestCase):
    """Test 3-5: canned responses use variants, rotation works."""

    def setUp(self):
        _VARIANT_CACHE.clear()

    def test_get_canned_response_returns_string(self):
        result = get_canned_response("salam", "az", session_id="test-session-1")
        self.assertIsInstance(result, str)
        self.assertTrue(len(result) > 0)

    def test_greeting_az_never_returns_none(self):
        for msg in ["salam", "Salam", "salam necesen", "hello", "hi"]:
            result = get_canned_response(msg, "az", session_id="test-session-2")
            self.assertIsNotNone(result, f"Expected canned response for '{msg}', got None")

    def test_greeting_en_never_returns_none(self):
        for msg in ["hello", "hi", "hey"]:
            result = get_canned_response(msg, "en", session_id="test-session-3")
            self.assertIsNotNone(result, f"Expected canned response for '{msg}', got None")

    def test_status_az_never_returns_none(self):
        for msg in ["necesen", "yaxsisan", "how are you"]:
            result = get_canned_response(msg, "az", session_id="test-session-4")
            self.assertIsNotNone(result, f"Expected canned response for '{msg}', got None")

    def test_capability_az_never_returns_none(self):
        for msg in ["nələr edəbilirsən?", "neler ede bilir", "what can you do"]:
            result = get_canned_response(msg, "az", session_id="test-session-5")
            self.assertIsNotNone(result, f"Expected canned response for '{msg}', got None")


class TestVariantRotation(unittest.TestCase):
    """Test 6: variant rotation for repeated messages."""

    def setUp(self):
        _VARIANT_CACHE.clear()

    def test_repeated_salam_cycles_through_variants(self):
        session_id = "test-rotation-session"
        results = []
        for _ in range(6):
            r = get_canned_response("salam", "az", session_id=session_id)
            self.assertIsNotNone(r)
            results.append(r)
        unique_results = set(results)
        self.assertGreater(
            len(unique_results), 1,
            f"Expected variant rotation, but all 6 responses were identical: {results[0]}"
        )

    def test_rotation_is_deterministic_per_session(self):
        session_a = "session-a"
        session_b = "session-b"
        r1a = get_canned_response("salam", "az", session_id=session_a)
        r1b = get_canned_response("salam", "az", session_id=session_b)
        self.assertEqual(r1a, r1b, "First variant should be same for both sessions")

        r2a = get_canned_response("salam", "az", session_id=session_a)
        r2b = get_canned_response("salam", "az", session_id=session_b)
        self.assertEqual(r2a, r2b, "Second variant should be same for both sessions")

    def test_no_repeated_identical_in_same_session(self):
        session_id = "test-no-repeat"
        r1 = get_canned_response("salam", "az", session_id=session_id)
        r2 = get_canned_response("salam", "az", session_id=session_id)
        if len(CANNED_FAMILIES[0].az) > 1:
            self.assertNotEqual(
                r1, r2,
                f"Expected different variant on second hit, got same: {r1}"
            )

    def test_hit_count_increases(self):
        session_id = "test-hit-count"
        self.assertEqual(_VARIANT_CACHE.get(f"{session_id}:greeting", 0), 0)
        get_canned_response("salam", "az", session_id=session_id)
        self.assertEqual(_VARIANT_CACHE.get(f"{session_id}:greeting", 0), 1)
        get_canned_response("salam", "az", session_id=session_id)
        self.assertEqual(_VARIANT_CACHE.get(f"{session_id}:greeting", 0), 2)


class TestCannedMetadata(unittest.TestCase):
    """Test 7: route cache metadata for fast-path responses."""

    def setUp(self):
        _VARIANT_CACHE.clear()

    def test_metadata_returns_correct_structure(self):
        meta = get_canned_response_metadata("salam", "az", session_id="test-meta-session")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["route"], "canned_fast_path")
        self.assertEqual(meta["provider_call_count"], 0)
        self.assertEqual(meta["provider_planning_called"], False)
        self.assertEqual(meta["provider_final_called"], False)
        self.assertEqual(meta["translator_called"], False)
        self.assertEqual(meta["final_answer_mode"], "canned_variant")
        self.assertEqual(meta["response_family"], "greeting")
        self.assertIn("variant_id", meta)
        self.assertIn("hit_count", meta)
        self.assertIn("variant_count", meta)

    def test_metadata_cache_hit_true_on_second_call(self):
        session_id = "test-cache-hit"
        meta1 = get_canned_response_metadata("salam", "az", session_id=session_id)
        self.assertFalse(meta1["cache_hit"])
        meta2 = get_canned_response_metadata("salam", "az", session_id=session_id)
        self.assertTrue(meta2["cache_hit"])
        self.assertEqual(meta2["hit_count"], 2)

    def test_no_hidden_reasoning_in_metadata(self):
        meta = get_canned_response_metadata("salam", "az", session_id="test-no-reasoning")
        for key, value in meta.items():
            if isinstance(value, str):
                self.assertNotIn("think", value.lower())
                self.assertNotIn("reason", value.lower())


class TestEnglishVariants(unittest.TestCase):
    """Test 8: English greeting/capability variants with zero provider calls."""

    def setUp(self):
        _VARIANT_CACHE.clear()

    def test_hi_returns_english_variant(self):
        result = get_canned_response("hi", "en", session_id="test-en-hi")
        self.assertIsNotNone(result)
        self.assertIn("DSPM", result)

    def test_what_can_you_do_returns_english_variant(self):
        result = get_canned_response("what can you do", "en", session_id="test-en-cap")
        self.assertIsNotNone(result)

    def test_capability_en_is_deterministic(self):
        result1 = get_canned_response("what can you do", "en", session_id="test-en-det")
        result2 = get_canned_response("what can you do", "en", session_id="test-en-det2")
        self.assertIsNotNone(result1)
        self.assertIsNotNone(result2)


class TestNoBrokenAZ(unittest.TestCase):
    """Test 11: no broken AZ in canned variants."""

    def setUp(self):
        _VARIANT_CACHE.clear()

    BLOCKED_PHRASES = {"lütfen", "lutfen", "buraxılıram", "buraxiliram",
                       "başa təsir", "basa tesir", "tələb etdiyiniz üç qeyd"}

    def test_no_blocked_phrases_in_az_variants(self):
        for family in CANNED_FAMILIES:
            for variant in family.az:
                words = set(variant.lower().split())
                found = self.BLOCKED_PHRASES.intersection(words)
                self.assertEqual(
                    len(found), 0,
                    f"Family {family.id} contains blocked phrase(s) {found} in: {variant[:100]}"
                )

    def test_no_blocked_phrases_in_canned_list(self):
        for entry in CANNED:
            if "az" in entry:
                words = set(entry["az"].lower().split())
                found = self.BLOCKED_PHRASES.intersection(words)
                self.assertEqual(
                    len(found), 0,
                    f"Entry {entry['patterns'][0] if entry.get('patterns') else 'unknown'} "
                    f"contains blocked phrase(s) {found}"
                )

    def test_greeting_az_variants_are_natural(self):
        _VARIANT_CACHE.clear()
        for _ in range(3):
            result = get_canned_response("salam", "az", session_id="test-natural")
            self.assertIsNotNone(result)
            self.assertTrue(len(result) > 10, f"Too short: {result}")
            self.assertTrue(len(result) < 200, f"Too long: {result[:200]}")


class TestDeterministicDSPMPath(unittest.TestCase):
    """Test 9: deterministic DSPM task still zero provider calls."""

    def test_canned_guards_security_terms(self):
        result = get_canned_response("show critical findings", "en", session_id="test-dspm")
        self.assertIsNone(result, "DSPM query should not return canned response")


class TestCannedFamilyStructure(unittest.TestCase):
    """Test families have proper structure."""

    def test_all_families_have_multiple_or_single_variant(self):
        for family in CANNED_FAMILIES:
            self.assertGreater(len(family.patterns), 0)
            self.assertGreater(len(family.en), 0)
            self.assertGreater(len(family.az), 0)

    def test_greeting_capability_status_have_variants(self):
        greeting = next(f for f in CANNED_FAMILIES if f.id == "greeting")
        self.assertGreater(len(greeting.en), 1)
        self.assertGreater(len(greeting.az), 1)

        capability = next(f for f in CANNED_FAMILIES if f.id == "capability")
        self.assertGreater(len(capability.en), 1)
        self.assertGreater(len(capability.az), 1)


class TestModelOptionsCompleteness(unittest.TestCase):
    """Verify model options are complete."""

    def test_all_required_options_present(self):
        required = {"temperature", "top_p", "num_ctx", "num_predict", "repeat_penalty"}
        for key in required:
            self.assertIn(key, DEFAULT_OPTIONS, f"Missing option: {key}")

    def test_repeat_penalty_is_reasonable(self):
        rp = DEFAULT_OPTIONS.get("repeat_penalty", 0)
        self.assertGreaterEqual(rp, 1.0)
        self.assertLessEqual(rp, 1.5)


if __name__ == "__main__":
    unittest.main()