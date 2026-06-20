"""Modelo de Proyecto y registro en memoria.

Un Proyecto agrupa: el repo remoto (GitHub/GitLab/Gitea o un bare local), el
espejo del servidor (clon que mantiene el central — "tiene todo el código"), el
tronco, y su versión/commit vigente. El registro permite que un mismo servidor
VibeSync orqueste VARIOS proyectos a la vez.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Project:
    project_id: str
    name: str
    remote: str                       # URL/ruta del repo (GitHub/… o bare local)
    trunk: str = "main"
    mirror_path: str | None = None    # clon del servidor (espejo)
    head_commit: str | None = None    # último commit conocido del tronco
    version: int = 0                  # se incrementa en cada actualización
    auto_sync: bool = True            # ¿propaga git_update a los IDEs?
    auth_token: str | None = None     # token para repos privados (NO se expone)
    # "cloud": el central (en VPS) consolida y hace push al remoto.
    # "host":  el host (tu IDE) es el que hace push; el central solo coordina.
    push_mode: str = "cloud"
    # Política de modelo por proyecto: piso de tier (0 = sin piso) y proveedor
    # preferido (vacío = el router elige por costo/latencia).
    model_tier_floor: int = 0
    model_provider: str = ""

    def to_public(self) -> dict:
        # Nunca exponer el token.
        return {
            "project_id": self.project_id,
            "name": self.name,
            "trunk": self.trunk,
            "remote": self.remote,
            "head_commit": self.head_commit,
            "version": self.version,
            "auto_sync": self.auto_sync,
            "push_mode": self.push_mode,
            "model_tier_floor": self.model_tier_floor,
            "model_provider": self.model_provider,
        }


@dataclass
class ProjectRegistry:
    _projects: dict[str, Project] = field(default_factory=dict)

    def register(self, project: Project) -> Project:
        self._projects[project.project_id] = project
        return project

    def get(self, project_id: str) -> Project | None:
        return self._projects.get(project_id)

    def list(self) -> list[Project]:
        return list(self._projects.values())

    def __contains__(self, project_id: str) -> bool:
        return project_id in self._projects

    # ── Persistencia ──────────────────────────────────────────────────────────
    def snapshot(self) -> dict:
        return {pid: asdict(p) for pid, p in self._projects.items()}

    def restore(self, data: dict) -> None:
        self._projects = {pid: Project(**d) for pid, d in (data or {}).items()}
