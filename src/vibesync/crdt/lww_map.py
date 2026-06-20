"""LWW-Map: un CRDT (Conflict-free Replicated Data Type) de tipo mapa.

Permite que VARIAS réplicas de VibeSync —o un IDE offline— editen el estado de
forma independiente y luego converjan **sin coordinación central** y sin
conflictos. Cada entrada lleva una marca de tiempo lógica de Lamport con
desempate por ``replica_id``, dando un orden total determinista. La fusión se
queda, por clave, con la entrada de marca más alta (Last-Writer-Wins).

Propiedades CRDT (probadas en tests): la fusión es **conmutativa, asociativa e
idempotente**, por lo que dos réplicas que intercambian su estado convergen al
mismo resultado sin importar el orden ni las repeticiones.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class _Entry:
    value: str | None
    lamport: int
    replica: str
    deleted: bool = False

    def ts(self) -> tuple[int, str]:
        return (self.lamport, self.replica)


class LWWMap:
    def __init__(self, replica_id: str) -> None:
        self.replica_id = replica_id
        self._clock = 0
        self._entries: dict[str, _Entry] = {}

    def _tick(self) -> int:
        self._clock += 1
        return self._clock

    def set(self, key: str, value: str) -> None:
        self._entries[key] = _Entry(value, self._tick(), self.replica_id, False)

    def delete(self, key: str) -> None:
        # Tombstone: una eliminación posterior gana sobre una escritura previa.
        self._entries[key] = _Entry(None, self._tick(), self.replica_id, True)

    def get(self, key: str) -> str | None:
        e = self._entries.get(key)
        return None if (e is None or e.deleted) else e.value

    def items(self) -> dict[str, str]:
        return {k: e.value for k, e in self._entries.items() if not e.deleted and e.value is not None}

    def merge(self, other: LWWMap) -> LWWMap:
        """Fusiona ``other`` en este mapa (conmutativa/asociativa/idempotente)."""
        for key, oe in other._entries.items():
            mine = self._entries.get(key)
            if mine is None or oe.ts() > mine.ts():
                self._entries[key] = _Entry(oe.value, oe.lamport, oe.replica, oe.deleted)
        # Avanza el reloj de Lamport para que escrituras futuras dominen.
        self._clock = max(self._clock, other._clock)
        return self

    def to_dict(self) -> dict:
        return {
            "replica_id": self.replica_id, "clock": self._clock,
            "entries": {k: {"value": e.value, "lamport": e.lamport,
                            "replica": e.replica, "deleted": e.deleted}
                        for k, e in self._entries.items()},
        }

    @classmethod
    def from_dict(cls, data: dict) -> LWWMap:
        m = cls(data.get("replica_id", "?"))
        m._clock = int(data.get("clock", 0))
        for k, ed in (data.get("entries") or {}).items():
            m._entries[k] = _Entry(ed.get("value"), int(ed["lamport"]),
                                   ed["replica"], bool(ed.get("deleted", False)))
        return m
