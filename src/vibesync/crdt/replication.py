"""Gestor de replicación multi-réplica: un LWW-Map CRDT por proyecto.

Cada nodo VibeSync tiene un ``replica_id``. Cuando consolida un cambio, lo
registra en el CRDT del proyecto. Dos nodos (o un nodo que estuvo offline)
intercambian sus exports y **convergen** al mismo estado sin coordinación.
"""
from __future__ import annotations

from vibesync.crdt.lww_map import LWWMap


class ReplicationManager:
    def __init__(self, replica_id: str) -> None:
        self.replica_id = replica_id
        self._maps: dict[str, LWWMap] = {}

    def _map(self, project_id: str) -> LWWMap:
        pid = project_id or "_default"
        m = self._maps.get(pid)
        if m is None:
            m = LWWMap(self.replica_id)
            self._maps[pid] = m
        return m

    def record(self, project_id: str, path: str, content_hash: str) -> None:
        self._map(project_id).set(path, content_hash)

    def remove(self, project_id: str, path: str) -> None:
        self._map(project_id).delete(path)

    def export(self, project_id: str) -> dict:
        return self._map(project_id).to_dict()

    def merge(self, project_id: str, remote: dict) -> dict:
        """Fusiona el export de otra réplica y devuelve el estado convergido."""
        self._map(project_id).merge(LWWMap.from_dict(remote))
        return self.state(project_id)

    def state(self, project_id: str) -> dict[str, str]:
        return self._map(project_id).items()

    def projects(self) -> list[str]:
        return list(self._maps)
