"""Proveedor genérico OpenAI-compatible (un solo conector para casi todo).

La mayoría de proveedores top hablan el formato OpenAI ``/chat/completions``, así
que con este conector + una URL base + (opcional) una API key, VibeSync soporta:
Kimi/Moonshot, GLM/Zhipu, Gemini (endpoint OpenAI-compat), OpenRouter, NVIDIA NIM
(Nemotron), Groq, OpenAI, modelos LOCALES (Ollama/LM Studio) y cualquier
*bridge* custom (Xiaomi MiMo, Trae, Devin, etc. — si exponen OpenAI-compat).
"""
from __future__ import annotations

import time

import httpx

from vibesync.routing.providers.base import LLMProvider, LLMResponse


class OpenAICompatProvider(LLMProvider):
    def __init__(self, name: str, model: str, api_key: str | None, base_url: str,
                 tier: int = 2, requires_key: bool = True) -> None:
        super().__init__(model, api_key or "")
        self.name = name
        self.tier = tier
        self._base = base_url.rstrip("/")
        self._requires_key = requires_key

    @property
    def available(self) -> bool:
        return bool(self._base) and (bool(self._api_key) or not self._requires_key)

    async def complete(self, *, system: str, prompt: str, max_tokens: int = 1024) -> LLMResponse:
        if not self.available:
            return self._simulated("sin endpoint o API key")
        headers = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "stream": False,
        }
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{self._base}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = data.get("usage", {})
        return LLMResponse(
            text=data["choices"][0]["message"]["content"],
            model=data.get("model", self.model),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            latency_ms=latency_ms,
        )
