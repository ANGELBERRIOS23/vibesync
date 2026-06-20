"""Modelo de costos/latencia y política de selección del router.

La política combina tres señales:
  * **complejidad** (severidad del conflicto) → nivel mínimo de capacidad,
  * **costo por token** estimado → minimizar gasto,
  * **latencia** estimada → respetar el SLA.

Precios en USD por 1K tokens (Anthropic confirmado; los demás son ilustrativos
y deben ajustarse a la tarifa vigente del proveedor — idealmente vía fetch).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from vibesync.models.schemas import ConflictSeverity


@dataclass
class ProviderProfile:
    """Perfil económico/operativo de un proveedor para el router."""

    name: str
    tier: int
    usd_per_1k_input: float
    usd_per_1k_output: float
    est_latency_ms: int
    available: bool = True


# Nivel de capacidad mínimo exigido por severidad de conflicto.
_REQUIRED_TIER: dict[ConflictSeverity, int] = {
    ConflictSeverity.NONE: 0,
    ConflictSeverity.TRIVIAL: 0,      # fast-path, sin LLM
    ConflictSeverity.SIMPLE: 1,       # MiniMax y superiores
    ConflictSeverity.MODERATE: 2,     # DeepSeek y superiores
    ConflictSeverity.SEVERE: 3,       # reservar Claude
}


@dataclass
class RoutingDecision:
    """Resultado de la selección del router (auditable)."""

    fast_path: bool                       # True ⇒ no se invoca ningún LLM
    chosen_provider: str | None
    required_tier: int
    estimated_cost_usd: float = 0.0
    estimated_latency_ms: int = 0
    over_budget: bool = False
    rationale: str = ""
    considered: list[dict] = field(default_factory=list)


class CostModel:
    """Mantiene los perfiles y elige proveedor según la política."""

    def __init__(self, profiles: list[ProviderProfile]) -> None:
        self._profiles: dict[str, ProviderProfile] = {p.name: p for p in profiles}

    def estimate_cost(self, name: str, est_in: int, est_out: int) -> float:
        p = self._profiles[name]
        return (est_in / 1000) * p.usd_per_1k_input + (est_out / 1000) * p.usd_per_1k_output

    def select(
        self,
        *,
        severity: ConflictSeverity,
        est_input_tokens: int,
        est_output_tokens: int,
        latency_budget_ms: int,
        cost_ceiling_usd: float,
        tier_floor: int = 0,
        prefer: str = "",
    ) -> RoutingDecision:
        # Política por proyecto: `tier_floor` sube el piso de capacidad exigida.
        required = max(_REQUIRED_TIER.get(severity, 1), tier_floor)

        # Fast-path: conflictos triviales/inexistentes no consumen LLM.
        if required == 0:
            return RoutingDecision(
                fast_path=True,
                chosen_provider=None,
                required_tier=0,
                rationale=f"Severidad '{severity.value}': resuelto por reglas, sin LLM.",
            )

        # Candidatos: disponibles y con capacidad suficiente.
        candidates: list[tuple[ProviderProfile, float]] = []
        considered: list[dict] = []
        for p in self._profiles.values():
            cost = self.estimate_cost(p.name, est_input_tokens, est_output_tokens)
            entry = {
                "provider": p.name,
                "tier": p.tier,
                "available": p.available,
                "est_cost_usd": round(cost, 6),
                "est_latency_ms": p.est_latency_ms,
                "eligible": p.available and p.tier >= required,
            }
            considered.append(entry)
            if p.available and p.tier >= required:
                candidates.append((p, cost))

        if not candidates:
            return RoutingDecision(
                fast_path=False,
                chosen_provider=None,
                required_tier=required,
                rationale=(
                    f"Sin proveedor disponible de tier ≥ {required} para severidad "
                    f"'{severity.value}'. Escalar a intervención humana."
                ),
                considered=considered,
            )

        # Preferir los que cumplen el SLA de latencia; si ninguno, considerar todos.
        within_sla = [(p, c) for p, c in candidates if p.est_latency_ms <= latency_budget_ms]
        pool = within_sla or candidates

        # Entre el pool, elegir el de menor costo estimado.
        chosen, cost = min(pool, key=lambda pc: pc[1])
        # Política por proyecto: si se prefiere un proveedor y es elegible, gana.
        if prefer:
            pinned = next(((p, c) for p, c in candidates if p.name == prefer), None)
            if pinned:
                chosen, cost = pinned
        over_budget = cost > cost_ceiling_usd

        sla_note = "" if within_sla else " (ningún candidato cumple el SLA; elegido el más barato)"
        budget_note = " ⚠ sobre tope de costo" if over_budget else ""
        return RoutingDecision(
            fast_path=False,
            chosen_provider=chosen.name,
            required_tier=required,
            estimated_cost_usd=round(cost, 6),
            estimated_latency_ms=chosen.est_latency_ms,
            over_budget=over_budget,
            rationale=(
                f"Severidad '{severity.value}' ⇒ tier ≥ {required}. "
                f"Elegido '{chosen.name}' (tier {chosen.tier}, ~${cost:.5f}, "
                f"~{chosen.est_latency_ms}ms){sla_note}{budget_note}."
            ),
            considered=considered,
        )
