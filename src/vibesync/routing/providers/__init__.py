"""Proveedores de LLM intercambiables tras una interfaz común."""
from vibesync.routing.providers.base import LLMProvider, LLMResponse
from vibesync.routing.providers.anthropic_provider import AnthropicProvider
from vibesync.routing.providers.deepseek import DeepSeekProvider
from vibesync.routing.providers.minimax import MiniMaxProvider

__all__ = [
    "LLMProvider",
    "LLMResponse",
    "AnthropicProvider",
    "DeepSeekProvider",
    "MiniMaxProvider",
]
