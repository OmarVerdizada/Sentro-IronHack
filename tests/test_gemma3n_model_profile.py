from __future__ import annotations

import importlib
import os
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


class Gemma3nModelProfileTests(unittest.TestCase):
    def test_default_model_profile_is_gemma3n_e4b(self):
        import backend.copilot.llm_client as llm_client

        original = {key: os.environ.get(key) for key in ("OLLAMA_MODEL", "OLLAMA_NUM_PREDICT", "OLLAMA_TIMEOUT", "OLLAMA_MAX_CONCURRENT")}
        try:
            for key in original:
                os.environ.pop(key, None)
            reloaded = importlib.reload(llm_client)
            self.assertEqual(reloaded.OLLAMA_MODEL, "gemma3n:e4b")
            self.assertEqual(reloaded.OLLAMA_NUM_PREDICT, 512)
            self.assertEqual(reloaded.OLLAMA_TIMEOUT, 35)
            self.assertEqual(reloaded.OLLAMA_MAX_CONCURRENT, 1)
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            importlib.reload(llm_client)

    def test_env_example_documents_gemma3n_profile(self):
        text = Path(".env.example").read_text(encoding="utf-8")
        self.assertIn("OLLAMA_MODEL=gemma3n:e4b", text)
        self.assertIn("OLLAMA_NUM_PREDICT=512", text)
        self.assertIn("OLLAMA_TIMEOUT=35", text)
        self.assertIn("OLLAMA_MAX_CONCURRENT=1", text)
        self.assertNotIn("OLLAMA_MODEL=qwen3:1.7b", text)

    def test_call_ollama_uses_configured_model_payload(self):
        import backend.copilot.llm_client as llm_client

        captured: dict = {}

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"message": {"content": "ok"}}

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, url, json):
                captured["url"] = url
                captured["payload"] = json
                return FakeResponse()

        with patch.object(llm_client.httpx, "AsyncClient", FakeClient):
            result = __import__("asyncio").run(llm_client.call_ollama([{"role": "user", "content": "hi"}], task_type="short_answer"))

        self.assertEqual(result, "ok")
        self.assertEqual(captured["payload"]["model"], llm_client.OLLAMA_MODEL)
        self.assertEqual(captured["payload"]["model"], "gemma3n:e4b")

    def test_think_blocks_are_stripped_by_guardrails(self):
        from backend.copilot.guardrails import clean_answer_text

        self.assertEqual(clean_answer_text("<think>hidden</think>\nVisible."), "Visible.")


if __name__ == "__main__":
    unittest.main()
