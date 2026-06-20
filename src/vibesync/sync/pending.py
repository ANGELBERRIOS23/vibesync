"""Registro de actualizaciones SOSTENIDAS (auto-pull bloqueado por seguridad).

Cuando el daemon del IDE detecta que un pull podría romper algo, NO actualiza:
reporta aquí la situación. El agente la consulta bajo demanda (tool MCP
``vibesync_pending_sync``) — así no se gastan tokens en cada cambio de git, solo
cuando hace falta una decisión.

Se guarda la última pendiente por (proyecto, sujeto) para no crecer sin límite.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class PendingUpdate:
    project_id: str
    reported_by: str            # principal.subject (qué dev/IDE la sostiene)
    kind: str                   # conflict_risk | diverged
    reason: str
    incoming_commit: str = ""
    incoming_files: list[str] = field(default_factory=list)
    local_changes: list[str] = field(default_factory=list)
    at: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


class PendingSyncStore:
    def __init__(self) -> None:
        # project_id -> { subject: PendingUpdate }
        self._items: dict[str, dict[str, PendingUpdate]] = {}

    def report(self, update: PendingUpdate) -> None:
        self._items.setdefault(update.project_id, {})[update.reported_by] = update

    def clear(self, project_id: str, subject: str) -> None:
        bucket = self._items.get(project_id)
        if bucket:
            bucket.pop(subject, None)
            if not bucket:
                self._items.pop(project_id, None)

    def list(self, project_id: str) -> list[PendingUpdate]:
        return list(self._items.get(project_id, {}).values())
