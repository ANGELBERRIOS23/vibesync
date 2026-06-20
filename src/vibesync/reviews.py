"""Canal de revisiones/hallazgos: para agentes autónomos (auditoría, seguridad).

Harnesses headless (openclaw, hermes, etc.) pueden conectarse SIN IDE, leer el
estado/auditoría/historial y **publicar hallazgos** aquí. Cada hallazgo se
difunde al Mission Control y dispara webhooks (n8n/Slack), permitiendo que varios
agentes autónomos colaboren (uno construye, otro audita) sobre el mismo proyecto.
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field


@dataclass
class Review:
    review_id: str
    project_id: str
    author: str
    kind: str               # security | audit | review | perf | ...
    severity: str           # info | low | medium | high | critical
    title: str
    detail: str = ""
    paths: list[str] = field(default_factory=list)
    at: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


class ReviewStore:
    def __init__(self) -> None:
        self._by_project: dict[str, list[Review]] = defaultdict(list)

    def add(self, *, project_id: str, author: str, kind: str, severity: str,
            title: str, detail: str = "", paths: list[str] | None = None) -> Review:
        r = Review(review_id=uuid.uuid4().hex[:12], project_id=project_id, author=author,
                   kind=kind, severity=severity, title=title, detail=detail,
                   paths=paths or [], at=time.time())
        self._by_project[project_id].append(r)
        return r

    def list(self, project_id: str, *, limit: int = 100) -> list[Review]:
        return self._by_project.get(project_id, [])[-limit:]

    def snapshot(self) -> dict:
        return {pid: [asdict(r) for r in revs] for pid, revs in self._by_project.items()}

    def restore(self, data: dict) -> None:
        self._by_project = defaultdict(list)
        for pid, revs in (data or {}).items():
            self._by_project[pid] = [Review(**d) for d in revs]
