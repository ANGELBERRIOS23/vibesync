"""Resolver de conflictos: decide la estrategia (sin depender de IA).

  * Sin conflicto  → ACCEPT (aplicar tal cual).
  * Con conflicto  → MERGE: difiere la fusión al *gate* del procesador, que hace
    una fusión 3-way **determinista** (tipo git) y solo usa IA si está habilitada
    y el conflicto es real (regiones solapadas).

`decide_route` sigue disponible para el enrutado/costos, pero la decisión de
fusión ya no requiere LLM aquí.
"""
from __future__ import annotations

from vibesync.models.schemas import (
    ConflictReport,
    Intent,
    Resolution,
    ResolutionStrategy,
)
from vibesync.routing.cost_model import RoutingDecision
from vibesync.routing.llm_router import LLMRouter


class ConflictResolver:
    def __init__(self, router: LLMRouter) -> None:
        self._router = router

    def decide_route(self, report: ConflictReport, *, tier_floor: int = 0,
                     prefer: str = "") -> RoutingDecision:
        """Enrutado por severidad/costo (para FinOps y para el merger si usa IA).

        ``tier_floor``/``prefer`` aplican la política de modelo del proyecto.
        """
        return self._router.decide(
            severity=report.severity, est_input_tokens=1200, est_output_tokens=400,
            tier_floor=tier_floor, prefer=prefer)

    async def resolve(
        self,
        intent: Intent,
        report: ConflictReport,
        *,
        current_version: int,
        decision: RoutingDecision | None = None,
    ) -> Resolution:
        if not report.has_conflict:
            return Resolution(
                intent_id=intent.intent_id, strategy=ResolutionStrategy.ACCEPT,
                accepted_changes=intent.changes, confidence=1.0,
                explanation="Sin solape con el árbol vigente.")
        # Con conflicto: difiere a la fusión 3-way determinista del gate.
        return Resolution(
            intent_id=intent.intent_id, strategy=ResolutionStrategy.MERGE,
            accepted_changes=intent.changes, confidence=0.5,
            explanation="Conflicto → fusión 3-way en el gate (determinista; IA opcional).")
