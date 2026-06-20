"""FinOps para coding con IA: libro de costos por proyecto.

Acumula el costo estimado de cada decisión del router (qué modelo, cuánto) para
que el equipo VEA el gasto en tiempo real y pueda ponerle topes (guardrails).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class ProjectCost:
    usd: float = 0.0
    calls: int = 0
    by_model: dict[str, float] = field(default_factory=lambda: defaultdict(float))

    def to_dict(self) -> dict:
        return {"usd": round(self.usd, 6), "calls": self.calls,
                "by_model": {k: round(v, 6) for k, v in self.by_model.items()}}


class CostLedger:
    def __init__(self) -> None:
        self._by_project: dict[str, ProjectCost] = defaultdict(ProjectCost)

    def add(self, project_id: str, usd: float, model: str | None) -> None:
        pc = self._by_project[project_id or "_default"]
        pc.usd += usd
        pc.calls += 1
        if model:
            pc.by_model[model] += usd

    def spent(self, project_id: str) -> float:
        return self._by_project.get(project_id or "_default", ProjectCost()).usd

    def snapshot(self) -> dict:
        return {pid: pc.to_dict() for pid, pc in self._by_project.items()}
