"""Groq free-tier LLM client (OpenAI-compatible chat completions over httpx)."""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from src.utils.config import Settings


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    logprobs: list[dict] | None = None  # top_logprobs of the first generated token


class LLMClient:
    """Minimal async chat client with a free-tier rate limiter and retry/backoff.

    Rate-limit sleeps are NOT counted in `latency_ms` (only the HTTP round-trip is),
    so latency penalties reflect model cost, not quota throttling.
    """

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        min_interval_s: float = 0.0,
        timeout_s: float = 60.0,
        max_retries: int = 4,
        extra_headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self.min_interval_s = min_interval_s
        self.max_retries = max_retries
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        headers.update(extra_headers or {})
        self._http = httpx.AsyncClient(
            base_url=base_url, headers=headers, timeout=timeout_s, transport=transport
        )
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def _throttle(self) -> None:
        async with self._lock:
            wait = self._last + self.min_interval_s - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()

    async def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int = 256,
        json_mode: bool = False,
        logprobs: bool = False,
        top_logprobs: int = 5,
    ) -> LLMResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if logprobs:
            payload["logprobs"] = True
            payload["top_logprobs"] = top_logprobs

        last_err: str = ""
        for attempt in range(self.max_retries + 1):
            await self._throttle()
            t0 = time.perf_counter()
            try:
                resp = await self._http.post("/chat/completions", json=payload)
            except httpx.HTTPError as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                await asyncio.sleep(min(2**attempt, 20))
                continue
            latency_ms = (time.perf_counter() - t0) * 1000
            if resp.status_code in (429, 500, 502, 503, 504):
                last_err = f"HTTP {resp.status_code}"
                try:
                    delay = float(resp.headers.get("retry-after", 2**attempt))
                except ValueError:
                    delay = 2**attempt
                await asyncio.sleep(min(delay, 30))
                continue
            if resp.status_code == 400 and ("tool_use_failed" in resp.text or "json_validate_failed" in resp.text):
                # Llama sometimes answers in tool-call format or emits invalid/empty JSON; Groq rejects it with 400.
                try:
                    fg = (resp.json().get("error") or {}).get("failed_generation")
                except ValueError:
                    fg = None
                if fg:  # the rejected text is still usable: our parser extracts the JSON from it
                    return LLMResult(text=fg, latency_ms=latency_ms)
                last_err = "empty generation (json_validate_failed/tool_use_failed)"
                payload.pop("response_format", None)  # retry without JSON mode; the prompt already demands JSON
                continue
            if resp.status_code >= 400:
                raise LLMError(f"{self.name} HTTP {resp.status_code}: {resp.text[:300]}")
            return self._parse(resp.json(), latency_ms)
        raise LLMError(f"{self.name} failed after retries: {last_err}")

    @staticmethod
    def _parse(data: dict, latency_ms: float) -> LLMResult:
        try:
            choice = data["choices"][0]
            text = (choice.get("message") or {}).get("content") or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"malformed completion: {str(data)[:200]}") from exc
        usage = data.get("usage") or {}
        top = None
        lp = choice.get("logprobs") or {}
        content = lp.get("content") if isinstance(lp, dict) else None
        if content:
            top = content[0].get("top_logprobs")
        return LLMResult(
            text=text,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            latency_ms=latency_ms,
            logprobs=top,
        )

    async def aclose(self) -> None:
        await self._http.aclose()


def get_groq_client(settings: Settings) -> LLMClient:
    return LLMClient(
        name="groq",
        base_url=settings.groq_base_url,
        api_key=settings.groq_api_key,
        min_interval_s=settings.groq_min_interval_s,
        timeout_s=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
    )


def extract_json(text: str) -> dict | None:
    """Best-effort JSON object extraction from LLM output (handles ``` fences and prose)."""
    if not text:
        return None
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        obj = json.loads(t)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(t[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None