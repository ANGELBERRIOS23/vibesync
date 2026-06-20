"""Interfaz común de proveedor de LLM.

Cada carril del router (Claude, DeepSeek, MiniMax) implementa ``complete``. Si
no hay API key configurada, el proveedor opera en modo *simulado* para que el
scaffold funcione sin credenciales (útil en desarrollo y CI).
"""
from __future__ import annotations

import abc
from dataclasses import dataclass


@dataclass
class LLMResponse:
    """Respuesta normalizada de cualquier proveedor."""

    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    simulated: bool = False


class LLMProvider(abc.ABC):
    """Contrato mínimo de un proveedor enrutado por VibeSync."""

    #: Identificador estable usado por el router y el modelo de costos.
    name: str
    #: Nivel de capacidad: 1 = rápido/económico … 3 = frontera.
    tier: int

    def __init__(self, model: str, api_key: str | None) -> None:
        self.model = model
        self._api_key = api_key

    @property
    def available(self) -> bool:
        """Disponible para tráfico real solo si hay credencial (si no, simulado)."""
        return bool(self._api_key)

    @abc.abstractmethod
    async def complete(
        self, *, system: str, prompt: str, max_tokens: int = 1024
    ) -> LLMResponse:
        """Genera una respuesta para ``prompt`` bajo la guía de ``system``."""

    def _simulated(self, note: str) -> LLMResponse:
        """Respuesta determinista cuando no hay credencial (modo dev/CI)."""
        return LLMResponse(
            text=f'{{"simulated": true, "provider": "{self.name}", "note": "{note}"}}',
            model=f"{self.model}#simulated",
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            simulated=True,
        )
