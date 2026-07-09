from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx


OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b-instruct")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "20"))
OLLAMA_MAX_CONCURRENT = int(os.getenv("OLLAMA_MAX_CONCURRENT", "2"))
_ollama_semaphore = asyncio.Semaphore(OLLAMA_MAX_CONCURRENT)


class LLMError(Exception):
    """Raised when the local model is unavailable or returns invalid data."""


async def call_ollama(messages: list[dict[str, str]], json_mode: bool = False, options: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    if json_mode:
        payload["format"] = "json"
    if options:
        payload["options"] = options

    async with _ollama_semaphore:
        try:
            async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
                response = await client.post(f"{OLLAMA_HOST}/api/chat", json=payload)
                response.raise_for_status()
        except (httpx.TimeoutException, httpx.HTTPError) as exc:
            raise LLMError("Local Ollama model is unavailable.") from exc

    try:
        data = response.json()
        return str(data.get("message", {}).get("content", "")).strip()
    except (ValueError, TypeError) as exc:
        raise LLMError("Local Ollama returned an invalid response.") from exc


async def stream_ollama(messages: list[dict[str, str]]) -> AsyncIterator[str]:
    payload = {"model": OLLAMA_MODEL, "messages": messages, "stream": True}
    async with _ollama_semaphore:
        try:
            async with httpx.AsyncClient(timeout=None) as client:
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
        except (httpx.TimeoutException, httpx.HTTPError) as exc:
            raise LLMError("Local Ollama streaming is unavailable.") from exc


async def check_ollama() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{OLLAMA_HOST}/api/tags")
            response.raise_for_status()
        return True
    except httpx.HTTPError:
        return False
