"""Registro de Árboles de Estado: uno por proyecto (multi-repo real).

Cada proyecto tiene su propio :class:`StateTree` aislado, de modo que las
colisiones, locks y versiones de un repo no interfieren con los de otro. Un
mismo host VibeSync coordina N repos a la vez.
"""
from __future__ import annotations

from dataclasses import asdict

from vibesync.core.state_tree import StateNode, StateTree

DEFAULT_PROJECT = "_default"


class StateStore:
    def __init__(self) -> None:
        self._trees: dict[str, StateTree] = {}

    def get(self, project_id: str | None) -> StateTree:
        pid = project_id or DEFAULT_PROJECT
        tree = self._trees.get(pid)
        if tree is None:
            tree = StateTree()
            self._trees[pid] = tree
        return tree

    def versions(self) -> dict[str, int]:
        return {pid: tree.version for pid, tree in self._trees.items()}

    # ── Persistencia ──────────────────────────────────────────────────────────
    # Snapshot best-effort (versión + nodos, sin el lock async): mantiene la
    # continuidad de versión con el historial tras un reinicio. Los locks son
    # efímeros y NO se persisten (se re-adquieren en vivo).
    def snapshot(self) -> dict:
        out: dict[str, dict] = {}
        for pid, tree in self._trees.items():
            nodes = {p: asdict(n) for p, n in tree._nodes.items()}  # noqa: SLF001
            for nd in nodes.values():
                nd["locked_by"] = None
                nd["lock_expires_at"] = None
            out[pid] = {"root_version": tree._root_version, "nodes": nodes}  # noqa: SLF001
        return out

    def restore(self, data: dict) -> None:
        for pid, d in (data or {}).items():
            tree = self.get(pid)
            tree._root_version = int(d.get("root_version", 0))           # noqa: SLF001
            tree._nodes = {p: StateNode(**nd) for p, nd in (d.get("nodes") or {}).items()}  # noqa: SLF001
