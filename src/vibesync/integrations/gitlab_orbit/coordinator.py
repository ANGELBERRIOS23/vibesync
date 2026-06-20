"""
OrbitCoordinator — la "acción concreta" del skill del hackathon (NO chat).

Dado una tarea, usa Orbit (contexto del codebase) + la lógica de coordinación de
VibeSync para producir un PLAN DE ASIGNACIÓN sin colisiones para una flota de
agentes: qué agente toca qué archivos, y qué zonas se pisarían.

Cómo encaja con el core de VibeSync (sin modificarlo):
  - `vibesync.contextgraph` : los CodeUnit de Orbit se inyectan como nodos de
    contexto.  TODO(wire): conectar con la API real del contextgraph.
  - `vibesync.conflict`     : detección de zonas que se pisan; el plan las respeta.
    TODO(wire): conectar con el detector real.
Mientras tanto trae un particionador autónomo (Union-Find por dependencias) para
que el skill ya corra end-to-end en la demo.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from .orbit_client import CodeUnit, OrbitClient


@dataclass
class Assignment:
    agent: str
    paths: list[str]
    rationale: str


@dataclass
class CoordinationPlan:
    task: str
    assignments: list[Assignment] = field(default_factory=list)
    collision_zones: list[list[str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "task": self.task,
            "assignments": [a.__dict__ for a in self.assignments],
            "collision_zones": self.collision_zones,
        }


class OrbitCoordinator:
    def __init__(self, orbit: Optional[OrbitClient] = None):
        self.orbit = orbit or OrbitClient()

    def plan_for_paths(self, task: str, paths: list[str], agents: int = 2) -> CoordinationPlan:
        """
        Flujo real: el agente Duo interpreta la tarea e identifica los archivos
        candidatos (`paths`); Orbit los enriquece con sus dependencias (imports);
        aquí se reparten en zonas sin colisión entre `agents` agentes.
        """
        units = self.orbit.units_for_paths(paths)
        return self.build_plan(task, units, agents)

    def build_plan(self, task: str, units: list[CodeUnit], agents: int) -> CoordinationPlan:
        plan = CoordinationPlan(task=task)
        plan.collision_zones = self._collision_zones(units)
        groups = self._partition_no_overlap(units)          # zonas independientes
        buckets: list[list[str]] = [[] for _ in range(max(1, agents))]
        for i, g in enumerate(sorted(groups, key=len, reverse=True)):
            buckets[i % len(buckets)].extend(u.path for u in g)
        for i, paths in enumerate(buckets):
            if paths:
                plan.assignments.append(Assignment(
                    agent=f"agent-{i + 1}",
                    paths=sorted(paths),
                    rationale="Zona sin solapamiento de dependencias (según Orbit)",
                ))
        return plan

    @staticmethod
    def _partition_no_overlap(units: list[CodeUnit]) -> list[list[CodeUnit]]:
        """Union-Find: une unidades que comparten dependencias → componentes = zonas."""
        parent: dict[str, str] = {}

        def find(x: str) -> str:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            parent[find(a)] = find(b)

        for u in units:
            find(u.path)
        # Unir unidades que comparten CUALQUIER dependencia (aunque la dep no sea
        # una unidad): si dos archivos tocan `db.py`, colisionan → misma zona/agente.
        dep_to_units: dict[str, list[str]] = defaultdict(list)
        for u in units:
            for dep in u.depends_on:
                dep_to_units[dep].append(u.path)
        for paths in dep_to_units.values():
            for p in paths[1:]:
                union(paths[0], p)
        comps: dict[str, list[CodeUnit]] = defaultdict(list)
        for u in units:
            comps[find(u.path)].append(u)
        return list(comps.values())

    @staticmethod
    def _collision_zones(units: list[CodeUnit]) -> list[list[str]]:
        """Dependencias usadas por >1 unidad = posible colisión (transparencia en el plan)."""
        dep_users: dict[str, list[str]] = defaultdict(list)
        for u in units:
            for dep in u.depends_on:
                dep_users[dep].append(u.path)
        return [sorted(set(users + [dep])) for dep, users in dep_users.items() if len(users) > 1]
