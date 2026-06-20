"""Carril MiniMax — validaciones rápidas / clasificaciones de bajo costo.

Usa el endpoint OpenAI-compatible v2 de MiniMax. Sin API key → modo simulado.
"""
from __future__ import annotations

import time

import httpx

from vibesync.routing.providers.base import LLMProvider, LLMResponse

_ENDPOINT = "https://api.minimax.chat/v1/text/chatcompletion_v2"


class MiniMaxProvider(LLMProvider):
    name = "minimax"
    tier = 1  # rápido / económico

    async def complete(
        self, *, system: str, prompt: str, max_tokens: int = 1024
    ) -> LLMResponse:
        if not self.available:
            return self._simulated("sin MINIMAX_API_KEY")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "stream": False,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(_ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = data.get("usage", {})
        choice = data["choices"][0]["message"]["content"]
        return LLMResponse(
            text=choice if isinstance(choice, str) else str(choice),
            model=data.get("model", self.model),
            input_tokens=usage.get("prompt_tokens", usage.get("total_tokens", 0)),
            output_tokens=usage.get("completion_tokens", 0),
            latency_ms=latency_ms,
        )
