from __future__ import annotations

import asyncio
import unittest

import httpx


class Gemma3nProviderHealthTests(unittest.TestCase):
    def test_daemon_and_show_ok_but_generate_500_is_unhealthy(self):
        from backend.copilot import llm_client

        calls: list[str] = []

        class FakeResponse:
            def __init__(self, status_code: int = 200, payload: dict | None = None):
                self.status_code = status_code
                self._payload = payload or {}
                self.text = "llama-server process has terminated"

            def raise_for_status(self):
                if self.status_code >= 400:
                    request = httpx.Request("POST", "http://test/api/generate")
                    response = httpx.Response(self.status_code, request=request, text=self.text)
                    raise httpx.HTTPStatusError("server error", request=request, response=response)

            def json(self):
                return self._payload

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url):
                calls.append(url)
                return FakeResponse(200, {})

            async def post(self, url, json):
                calls.append(url)
                if url.endswith("/api/show"):
                    return FakeResponse(200, {"model": "gemma3n:e4b"})
                return FakeResponse(500, {"error": "llama-server process has terminated"})

        async def run():
            original = llm_client._MODEL_HEALTH_CACHE
            llm_client._MODEL_HEALTH_CACHE = None
            try:
                with unittest.mock.patch.object(llm_client.httpx, "AsyncClient", FakeClient):
                    return await llm_client.check_ollama_model_health("gemma3n:e4b", ttl_seconds=0)
            finally:
                llm_client._MODEL_HEALTH_CACHE = original

        health = asyncio.run(run())
        self.assertIn(health.status, {"model_500", "model_show_ok_but_generate_failed", "model_crashed"})
        self.assertTrue(health.daemon_reachable)
        self.assertTrue(health.model_present)
        self.assertTrue(any(call.endswith("/api/show") for call in calls))
        self.assertTrue(any(call.endswith("/api/generate") for call in calls))

    def test_tiny_generate_timeout_is_classified_as_model_timeout(self):
        from backend.copilot import llm_client

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url):
                class Response:
                    def raise_for_status(self):
                        return None

                return Response()

            async def post(self, url, json):
                if url.endswith("/api/show"):
                    class Response:
                        def raise_for_status(self):
                            return None

                    return Response()
                raise httpx.TimeoutException("too slow")

        async def run():
            original = llm_client._MODEL_HEALTH_CACHE
            llm_client._MODEL_HEALTH_CACHE = None
            try:
                with unittest.mock.patch.object(llm_client.httpx, "AsyncClient", FakeClient):
                    return await llm_client.check_ollama_model_health("gemma3n:e4b", ttl_seconds=0)
            finally:
                llm_client._MODEL_HEALTH_CACHE = original

        health = asyncio.run(run())
        self.assertEqual(health.status, "model_timeout")


if __name__ == "__main__":
    unittest.main()
