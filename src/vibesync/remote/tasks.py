"""Tareas dirigibles (remote-control).

El admin crea una tarea desde el chat ("agrega login OAuth a repo-frontend") o la
CLI; un **worker** (cualquier harness vía MCP/HTTP) la reclama, trabaja, reporta
avance y propone cambios. El admin sigue el hilo y la dirige (*steering*) con más
mensajes — todo desde el teléfono. La ejecución vive en el worker; VibeSync es la
capa de sincronización/coordinación (como el sync layer del remote control de Claude).
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field

# Estados no terminales (la tarea sigue viva / dirigible).
LIVE = ("queued", "claimed", "working", "awaiting_approval")
TERMINAL = ("done", "failed", "cancelled")


@dataclass
class RemoteTask:
    task_id: str
    project_id: str
    title: str
    instruction: str
    created_by: str
    status: str = "queued"
    assignee: str = ""                                   # subject del worker que la reclamó
    thread: list[dict] = field(default_factory=list)     # {role, text, at}
    result: str = ""
    at: float = 0.0
    updated_at: float = 0.0

    def add_message(self, role: str, text: str) -> dict:
        msg = {"role": role, "text": text, "at": time.time()}
        self.thread.append(msg)
        self.updated_at = msg["at"]
        return msg

    def to_dict(self) -> dict:
        return asdict(self)


class TaskStore:
    def __init__(self) -> None:
        self._items: dict[str, RemoteTask] = {}
        self._by_project: dict[str, list[str]] = defaultdict(list)

    def create(self, *, project_id: str, title: str, instruction: str,
               created_by: str) -> RemoteTask:
        t = RemoteTask(task_id=uuid.uuid4().hex[:12], project_id=project_id,
                       title=title[:120] or "tarea", instruction=instruction,
                       created_by=created_by, at=time.time(), updated_at=time.time())
        t.add_message("admin", instruction)
        self._items[t.task_id] = t
        self._by_project[project_id].append(t.task_id)
        return t

    def get(self, task_id: str) -> RemoteTask | None:
        return self._items.get(task_id)

    def list(self, *, project_id: str | None = None, status: str | None = None,
             limit: int = 50) -> list[RemoteTask]:
        ids = self._by_project.get(project_id, []) if project_id else list(self._items)
        out = [self._items[i] for i in ids if i in self._items]
        if status:
            out = [t for t in out if t.status == status]
        return sorted(out, key=lambda t: t.at)[-limit:]

    def claim(self, task_id: str, *, worker: str) -> RemoteTask | None:
        t = self._items.get(task_id)
        if t is None or t.status != "queued":
            return None
        t.status, t.assignee, t.updated_at = "working", worker, time.time()
        t.add_message("system", f"reclamada por {worker}")
        return t

    def claim_next(self, *, project_id: str | None, worker: str) -> RemoteTask | None:
        for t in self.list(project_id=project_id, status="queued"):
            return self.claim(t.task_id, worker=worker)
        return None

    def set_status(self, task_id: str, status: str, *, result: str = "") -> RemoteTask | None:
        t = self._items.get(task_id)
        if t is None:
            return None
        t.status, t.updated_at = status, time.time()
        if result:
            t.result = result
        return t

    def active_for(self, project_id: str) -> RemoteTask | None:
        """Tarea viva más reciente del proyecto (destino del *steering* por chat)."""
        live = [t for t in self.list(project_id=project_id) if t.status in LIVE]
        return max(live, key=lambda t: t.updated_at) if live else None

    def snapshot(self) -> dict:
        return {tid: asdict(t) for tid, t in self._items.items()}

    def restore(self, data: dict) -> None:
        self._items = {}
        self._by_project = defaultdict(list)
        for tid, d in (data or {}).items():
            task = RemoteTask(**d)
            self._items[tid] = task
            self._by_project[task.project_id].append(tid)
