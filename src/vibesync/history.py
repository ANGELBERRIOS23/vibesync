"""Historia y time-travel: cada commit queda registrado y es reversible.

Guarda, por proyecto, el conjunto de cambios de cada commit (incluido el
contenido) para poder:
  * listar el historial (con autor → "agent-blame"),
  * reconstruir el estado de los archivos en cualquier versión, y
  * **revertir** a una versión previa generando un commit de reversión
    (append-only, estilo `git revert` — no reescribe la historia).
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from vibesync.models.schemas import ChangeOp, FileChange


@dataclass
class CommitRecord:
    commit_id: str
    project_id: str
    version: int
    actor: str
    timestamp: float
    message: str
    # path -> contenido (None = el archivo fue eliminado en este commit)
    files: dict[str, str | None] = field(default_factory=dict)

    def summary(self) -> dict:
        """Vista ligera (sin contenido) para listar el historial."""
        return {"commit_id": self.commit_id, "version": self.version, "actor": self.actor,
                "timestamp": self.timestamp, "message": self.message, "paths": list(self.files)}


class HistoryStore:
    def __init__(self, path: str | Path = "data/history.jsonl", *, keep: int = 1000) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._commits: list[CommitRecord] = []
        self._keep = keep
        if self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._commits.append(CommitRecord(**json.loads(line)))

    def record(self, *, project_id: str, version: int, actor: str, message: str,
               files: dict[str, str | None]) -> CommitRecord:
        rec = CommitRecord(commit_id=uuid.uuid4().hex[:12], project_id=project_id,
                           version=version, actor=actor, timestamp=time.time(),
                           message=message, files=files)
        self._commits.append(rec)
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
        return rec

    def _project_commits(self, project_id: str) -> list[CommitRecord]:
        return sorted((c for c in self._commits if c.project_id == project_id),
                      key=lambda c: c.version)

    def list(self, project_id: str, *, limit: int = 50) -> list[dict]:
        return [c.summary() for c in self._project_commits(project_id)][-limit:]

    def latest_version(self, project_id: str) -> int:
        commits = self._project_commits(project_id)
        return commits[-1].version if commits else 0

    def state_at(self, project_id: str, version: int) -> dict[str, str]:
        """Reconstruye {ruta: contenido} tal como estaba en ``version``."""
        state: dict[str, str] = {}
        for c in self._project_commits(project_id):
            if c.version > version:
                break
            for path, content in c.files.items():
                if content is None:
                    state.pop(path, None)
                else:
                    state[path] = content
        return state

    def revert_changeset(self, project_id: str, to_version: int) -> list[FileChange]:
        """Cambios necesarios para llevar el estado actual al de ``to_version``."""
        current = self.state_at(project_id, self.latest_version(project_id))
        target = self.state_at(project_id, to_version)
        changes: list[FileChange] = []
        for path, content in target.items():
            if current.get(path) != content:
                op = ChangeOp.UPDATE if path in current else ChangeOp.CREATE
                changes.append(FileChange(path=path, op=op, proposed_content=content))
        for path in current:
            if path not in target:
                changes.append(FileChange(path=path, op=ChangeOp.DELETE))
        return changes
