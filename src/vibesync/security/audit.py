"""Auditoría append-only: cada intento de edición queda trazado.

Registra QUIÉN (principal), QUÉ (intent + rutas), CUÁNDO y el RESULTADO de cada
operación. Persiste como JSONL (una línea por evento) y conserva un buffer en
memoria de los últimos N registros para consulta rápida.
"""
from __future__ import annotations

import json
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

from vibesync.models.schemas import Principal


@dataclass
class AuditRecord:
    """Un evento auditable e inmutable."""

    record_id: str
    timestamp: float
    action: str                      # p. ej. "intent.propose", "sandbox.reject"
    subject: str                     # quién (principal.subject)
    role: str
    session_id: str
    paths: list[str] = field(default_factory=list)
    outcome: str = "ok"              # ok | rejected | error | escalated
    detail: dict = field(default_factory=dict)


class AuditLog:
    """Escritor de auditoría con respaldo en disco y buffer en memoria."""

    def __init__(self, path: str | Path = "audit/vibesync-audit.jsonl", *, buffer: int = 1000):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._recent: deque[AuditRecord] = deque(maxlen=buffer)

    def record(
        self,
        *,
        action: str,
        principal: Principal,
        paths: list[str] | None = None,
        outcome: str = "ok",
        detail: dict | None = None,
    ) -> AuditRecord:
        rec = AuditRecord(
            record_id=uuid.uuid4().hex,
            timestamp=time.time(),
            action=action,
            subject=principal.subject,
            role=principal.role,
            session_id=principal.session_id,
            paths=paths or [],
            outcome=outcome,
            detail=detail or {},
        )
        self._recent.append(rec)
        # Append atómico (una línea = un evento).
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
        return rec

    def recent(self, *, session_id: str | None = None, limit: int = 100) -> list[AuditRecord]:
        items = list(self._recent)
        if session_id:
            items = [r for r in items if r.session_id == session_id]
        return items[-limit:]
