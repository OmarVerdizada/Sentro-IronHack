from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx

_log = logging.getLogger(__name__)

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "25"))
OLLAMA_MAX_CONCURRENT = int(os.getenv("OLLAMA_MAX_CONCURRENT", "1"))
OLLAMA_NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "256"))
_ollama_semaphore = asyncio.Semaphore(OLLAMA_MAX_CONCURRENT)

DEFAULT_OPTIONS: dict[str, Any] = {
    "temperature": float(os.getenv("OLLAMA_TEMPERATURE", "0.2")),
    "top_p": float(os.getenv("OLLAMA_TOP_P", "0.8")),
    "num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "4096")),
    "num_predict": OLLAMA_NUM_PREDICT,
    "repeat_penalty": float(os.getenv("OLLAMA_REPEAT_PENALTY", "1.1")),
}

Qwen3_STOP_TOKENS: list[str] = []

class LLMError(Exception):
    """Raised when the local model is unavailable or returns invalid data.

    Attributes:
        error_code: Machine-readable code (e.g. MODEL_NOT_FOUND, OLLAMA_TIMEOUT).
    """

    def __init__(self, message: str, error_code: str | None = None):
        super().__init__(message)
        self.error_code = error_code or "LLM_ERROR"


def _http_error_detail(exc: httpx.HTTPStatusError) -> str:
    """Extract a developer-facing detail string from an HTTP error."""
    status = exc.response.status_code
    try:
        body = exc.response.json()
        msg = body.get("error", "") if isinstance(body, dict) else str(body)
    except Exception:
        msg = exc.response.text[:200]
    return f"HTTP {status}: {msg}"


async def call_ollama(messages: list[dict[str, str]], json_mode: bool = False, options: dict[str, Any] | None = None, max_tokens: int | None = None) -> str:
    merged_options = dict(DEFAULT_OPTIONS)
    if max_tokens is not None:
        merged_options["num_predict"] = max_tokens
    if options:
        merged_options.update(options)
    payload: dict[str, Any] = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": merged_options,
    }
    if json_mode:
        payload["format"] = "json"
    if Qwen3_STOP_TOKENS:
        payload["stop"] = Qwen3_STOP_TOKENS

    async with _ollama_semaphore:
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
                response = await client.post(f"{OLLAMA_HOST}/api/chat", json=payload)
                response.raise_for_status()
        except httpx.ConnectError:
            _log.error("Ollama server unreachable at %s", OLLAMA_HOST)
            raise LLMError(
                "Cannot connect to Ollama. Is the Ollama server running?",
                "OLLAMA_UNREACHABLE",
            ) from None
        except httpx.TimeoutException:
            _log.error("Ollama request timed out after %.1fs", OLLAMA_TIMEOUT)
            raise LLMError(
                f"Ollama did not respond within {int(OLLAMA_TIMEOUT)}s. The model may be loading or the request is too complex.",
                "OLLAMA_TIMEOUT",
            ) from None
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            if exc.response.status_code == 404:
                _log.error("Model '%s' not found in Ollama. %s", OLLAMA_MODEL, detail)
                raise LLMError(
                    f"Model '{OLLAMA_MODEL}' is not installed in Ollama. Run: ollama pull {OLLAMA_MODEL}",
                    "MODEL_NOT_FOUND",
                ) from exc
            _log.error("Ollama HTTP error: %s", detail)
            raise LLMError(
                f"Ollama returned an error: {detail}",
                "OLLAMA_ERROR",
            ) from exc
        except httpx.HTTPError as exc:
            _log.error("Ollama connection error: %s", exc)
            raise LLMError(
                "Cannot connect to Ollama. Is the Ollama server running?",
                "OLLAMA_UNREACHABLE",
            ) from exc

    try:
        data = response.json()
        content = str(data.get("message", {}).get("content", "")).strip()
        return content
    except (ValueError, TypeError) as exc:
        _log.error("Ollama returned invalid JSON: %s", exc)
        raise LLMError(
            "Ollama returned an invalid response.",
            "OLLAMA_INVALID_RESPONSE",
        ) from exc


async def stream_ollama(messages: list[dict[str, str]]) -> AsyncIterator[str]:
    payload = {"model": OLLAMA_MODEL, "messages": messages, "stream": True, "think": False, "options": dict(DEFAULT_OPTIONS)}
    async with _ollama_semaphore:
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT + 5) as client:
                async with client.stream("POST", f"{OLLAMA_HOST}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        content = str(chunk.get("message", {}).get("content", ""))
                        if content:
                            yield content
                        if chunk.get("done") is True:
                            break
        except httpx.ConnectError:
            raise LLMError(
                "Cannot connect to Ollama for streaming.",
                "OLLAMA_UNREACHABLE",
            ) from None
        except httpx.TimeoutException:
            raise LLMError(
                f"Ollama streaming timed out after {int(OLLAMA_TIMEOUT)}s.",
                "OLLAMA_TIMEOUT",
            ) from None
        except (httpx.TimeoutException, httpx.HTTPError) as exc:
            _log.error("Ollama streaming error: %s", exc)
            raise LLMError(
                "Ollama streaming is unavailable.",
                "OLLAMA_STREAM_ERROR",
            ) from exc


async def check_ollama() -> bool:
    """Check Ollama server is reachable."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{OLLAMA_HOST}/api/tags")
            response.raise_for_status()
        return True
    except httpx.HTTPError:
        return False


async def check_ollama_model() -> dict[str, Any]:
    """Check if the configured Ollama model is available.

    Returns a dict with keys:
      - configured: the configured model name
      - available: list of installed model names
      - ready: bool, whether the configured model is in the available list
    """
    available: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA_HOST}/api/tags")
            response.raise_for_status()
            data = response.json()
            for model in data.get("models", []):
                name = model.get("name", "")
                if name:
                    available.append(name)
    except httpx.HTTPError:
        pass
    return {
        "configured": OLLAMA_MODEL,
        "available": available,
        "ready": OLLAMA_MODEL in available,
    }
