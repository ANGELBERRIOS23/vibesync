"""Carril Claude — reservado para colisiones estructurales severas.

Usa el SDK oficial de Anthropic con el modelo por defecto ``claude-opus-4-8`` y
*adaptive thinking* + ``effort: high`` (apropiado para fusiones estructurales
difíciles). Sin API key, cae a modo simulado.
"""
from __future__ import annotations

import time

from vibesync.routing.providers.base import LLMProvider, LLMResponse


class AnthropicProvider(LLMProvider):
    name = "claude"
    tier = 3  # frontera

    async def complete(
        self, *, system: str, prompt: str, max_tokens: int = 1024
    ) -> LLMResponse:
        if not self.available:
            return self._simulated("sin ANTHROPIC_API_KEY")

        # Import diferido: el scaffold debe importar aunque falte el paquete.
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=self._api_key)
        started = time.perf_counter()
        message = await client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        text = "".join(b.text for b in message.content if b.type == "text")
        return LLMResponse(
            text=text,
            model=message.model,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
            latency_ms=latency_ms,
        )
