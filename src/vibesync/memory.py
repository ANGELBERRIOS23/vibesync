"""Memoria de equipo: decisiones y convenciones compartidas entre agentes.

Notas cortas y persistentes (JSONL) por proyecto. Un agente nuevo —humano o
IA— hereda el contexto del equipo: por qué se hizo algo, convenciones, gotchas.
Se expone por REST y como tool MCP para que cualquier IDE/agente la lea y escriba.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Note:
    note_id: str
    project_id: str
    author: str
    text: str
    tags: list[str] = field(default_factory=list)
    at: float = 0.0


class TeamMemory:
    def __init__(self, path: str | Path = "data/team-memory.jsonl", *, keep: int = 2000) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._notes: list[Note] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._notes.append(Note(**json.loads(line)))

    def add(self, *, project_id: str, author: str, text: str, tags: list[str] | None = None) -> Note:
        note = Note(note_id=uuid.uuid4().hex[:12], project_id=project_id, author=author,
                    text=text, tags=tags or [], at=time.time())
        self._notes.append(note)
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(note), ensure_ascii=False) + "\n")
        return note

    def list(self, project_id: str, *, limit: int = 50, tag: str | None = None) -> list[Note]:
        items = [n for n in self._notes if n.project_id == project_id]
        if tag:
            items = [n for n in items if tag in n.tags]
        return items[-limit:]
