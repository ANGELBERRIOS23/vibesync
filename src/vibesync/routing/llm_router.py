"""Router dinámico de LLMs.

Construye los proveedores desde la configuración, mantiene su perfil de
costo/latencia y, dado un conflicto, decide a quién delegar:

    decide()  → RoutingDecision (a quién y por qué; auditable, sin gastar tokens)
    complete()→ ejecuta la decisión contra el proveedor elegido

Política: DeepSeek/MiniMax para validaciones rápidas y fusiones de complejidad
baja-media; Claude reservado para colisiones estructurales severas.
"""
from __future__ import annotations

from vibesync.config import Settings
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.cost_model import CostModel, ProviderProfile, RoutingDecision
from vibesync.routing.providers import (
    AnthropicProvider,
    DeepSeekProvider,
    LLMProvider,
    LLMResponse,
    MiniMaxProvider,
)

# Precios USD/1K tokens y latencia estimada. Anthropic confirmado (Opus 4.8:
# $5/$25 por 1M). DeepSeek/MiniMax ilustrativos — ajustar a tarifa vigente.
_DEFAULT_PRICING: dict[str, dict] = {
    "minimax": {"tier": 1, "in": 0.0002, "out": 0.0011, "latency_ms": 800},
    "deepseek": {"tier": 2, "in": 0.00027, "out": 0.0011, "latency_ms": 1500},
    "claude": {"tier": 3, "in": 0.005, "out": 0.025, "latency_ms": 3500},
}


class LLMRouter:
    def __init__(
        self,
        *,
        providers: dict[str, LLMProvider],
        cost_model: CostModel,
        latency_budget_ms: int,
        cost_ceiling_usd: float,
    ) -> None:
        self._providers = providers
        self._cost_model = cost_model
        self._latency_budget_ms = latency_budget_ms
        self._cost_ceiling_usd = cost_ceiling_usd

    @classmethod
    def from_settings(cls, settings: Settings) -> LLMRouter:
        providers: dict[str, LLMProvider] = {
            "minimax": MiniMaxProvider(settings.minimax_model, settings.minimax_api_key),
            "deepseek": DeepSeekProvider(settings.deepseek_model, settings.deepseek_api_key),
            "claude": AnthropicProvider(settings.anthropic_model, settings.anthropic_api_key),
        }
        from vibesync.routing.presets import PRESETS
        from vibesync.routing.providers.openai_compat import OpenAICompatProvider

        pricing = dict(_DEFAULT_PRICING)
        # Proveedores extra OpenAI-compatibles (activos si tienen API key).
        for name, pr in PRESETS.items():
            key = getattr(settings, f"{name}_api_key", None)
            if not key:
                continue
            model = getattr(settings, f"{name}_model", "") or pr["model"]
            providers[name] = OpenAICompatProvider(name, model, key, pr["base"], pr["tier"])
            pricing[name] = {"tier": pr["tier"], "in": pr["in"], "out": pr["out"],
                             "latency_ms": pr["lat"]}
        # Modelo local (sin API key) — gratis, prioritario por costo 0.
        if settings.local_base_url:
            providers["local"] = OpenAICompatProvider(
                "local", settings.local_model, settings.local_api_key,
                settings.local_base_url, settings.local_tier, requires_key=False)
            pricing["local"] = {"tier": settings.local_tier, "in": 0.0, "out": 0.0,
                                "latency_ms": 1200}
        # Slot custom (riesgo, opt-in explícito).
        if settings.custom_base_url and settings.allow_risky_auth:
            providers[settings.custom_name] = OpenAICompatProvider(
                settings.custom_name, settings.custom_model, settings.custom_api_key,
                settings.custom_base_url, settings.custom_tier, requires_key=False)
            pricing[settings.custom_name] = {"tier": settings.custom_tier, "in": 0.0,
                                             "out": 0.0, "latency_ms": 1500}
        profiles = [
            ProviderProfile(
                name=name, tier=pricing[name]["tier"],
                usd_per_1k_input=pricing[name]["in"], usd_per_1k_output=pricing[name]["out"],
                est_latency_ms=pricing[name]["latency_ms"], available=providers[name].available,
            )
            for name in providers
        ]
        return cls(
            providers=providers,
            cost_model=CostModel(profiles),
            latency_budget_ms=settings.routing_latency_budget_ms,
            cost_ceiling_usd=settings.routing_cost_ceiling_usd,
        )

    def decide(
        self,
        *,
        severity: ConflictSeverity,
        est_input_tokens: int,
        est_output_tokens: int,
        tier_floor: int = 0,
        prefer: str = "",
    ) -> RoutingDecision:
        return self._cost_model.select(
            severity=severity,
            est_input_tokens=est_input_tokens,
            est_output_tokens=est_output_tokens,
            latency_budget_ms=self._latency_budget_ms,
            cost_ceiling_usd=self._cost_ceiling_usd,
            tier_floor=tier_floor,
            prefer=prefer,
        )

    async def complete(
        self,
        decision: RoutingDecision,
        *,
        system: str,
        prompt: str,
        max_tokens: int = 1024,
    ) -> LLMResponse | None:
        """Ejecuta la decisión. Devuelve ``None`` en fast-path o sin proveedor."""
        if decision.fast_path or not decision.chosen_provider:
            return None
        provider = self._providers[decision.chosen_provider]
        return await provider.complete(system=system, prompt=prompt, max_tokens=max_tokens)
