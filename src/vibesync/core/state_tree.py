"""Árbol de Estado autoritativo y versionado.

Es la "fuente de verdad" que se sincroniza con los agentes locales ANTES de que
toquen su disco. Cada mutación incrementa una versión raíz monotónica (estilo
Lamport) para que un agente pueda detectar si el snapshot sobre el que planificó
sigue vigente (control de concurrencia optimista).

Diseñado para baja latencia: estructura en memoria + un único ``asyncio.Lock``.
Para despliegues multi-réplica, respaldar con Redis/Postgres detrás de esta API.
"""
from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import asdict, dataclass, field

from vibesync.models.schemas import ChangeOp, FileChange


@dataclass
class StateNode:
    """Estado de un único archivo dentro del árbol."""

    path: str
    content_hash: str
    version: int
    updated_by: str
    updated_at: float
    locked_by: str | None = None
    lock_expires_at: float | None = None


@dataclass
class StateSnapshot:
    """Foto inmutable del árbol entregada a un agente antes de que actúe."""

    root_version: int
    issued_at: float
    nodes: dict[str, dict] = field(default_factory=dict)


class StateTree:
    """Árbol de estado en memoria, seguro para concurrencia asíncrona."""

    def __init__(self, *, default_lock_ttl: float = 30.0) -> None:
        self._nodes: dict[str, StateNode] = {}
        self._root_version: int = 0
        self._lock = asyncio.Lock()
        self._default_lock_ttl = default_lock_ttl

    # ── Utilidades ───────────────────────────────────────────────────────────
    @staticmethod
    def hash_content(content: str | bytes | None) -> str:
        """SHA-256 hex del contenido (cadena vacía → hash de b'')."""
        if content is None:
            content = b""
        if isinstance(content, str):
            content = content.encode("utf-8")
        return hashlib.sha256(content).hexdigest()

    @property
    def version(self) -> int:
        return self._root_version

    def paths(self) -> list[str]:
        """Lista (best-effort, sin lock) de rutas conocidas — para vistas/grafo."""
        return list(self._nodes)

    # ── Lectura ───────────────────────────────────────────────────────────────
    async def snapshot(self) -> StateSnapshot:
        """Devuelve una copia consistente del árbol y su versión raíz."""
        async with self._lock:
            return StateSnapshot(
                root_version=self._root_version,
                issued_at=time.time(),
                nodes={path: asdict(node) for path, node in self._nodes.items()},
            )

    async def is_current(self, base_version: int) -> bool:
        async with self._lock:
            return base_version >= self._root_version

    # ── Bloqueos (reserva optimista de rutas) ────────────────────────────────
    async def acquire_locks(
        self, paths: list[str], owner: str, ttl: float | None = None
    ) -> list[str]:
        """Intenta bloquear ``paths`` para ``owner``. Devuelve las rutas en conflicto."""
        ttl = ttl if ttl is not None else self._default_lock_ttl
        now = time.time()
        conflicts: list[str] = []
        async with self._lock:
            for path in paths:
                node = self._nodes.get(path)
                if node and node.locked_by and node.locked_by != owner:
                    if node.lock_expires_at and node.lock_expires_at > now:
                        conflicts.append(path)
            if conflicts:
                return conflicts
            for path in paths:
                node = self._nodes.get(path) or self._ensure_node(path, owner, now)
                node.locked_by = owner
                node.lock_expires_at = now + ttl
        return []

    async def release_locks(self, paths: list[str], owner: str) -> None:
        async with self._lock:
            for path in paths:
                node = self._nodes.get(path)
                if node and node.locked_by == owner:
                    node.locked_by = None
                    node.lock_expires_at = None

    # ── Detección de conflictos (pre-vuelo) ──────────────────────────────────
    async def analyze(
        self, changes: list[FileChange], owner: str
    ) -> tuple[list[str], list[str]]:
        """Devuelve ``(stale_paths, locked_paths)`` para un conjunto de cambios.

        - ``stale_paths``: el ``base_hash`` enviado no coincide con el vigente.
        - ``locked_paths``: la ruta está bloqueada por otro principal.
        """
        now = time.time()
        stale: list[str] = []
        locked: list[str] = []
        async with self._lock:
            for change in changes:
                node = self._nodes.get(change.path)
                if node and node.locked_by and node.locked_by != owner:
                    if node.lock_expires_at and node.lock_expires_at > now:
                        locked.append(change.path)
                # Staleness solo aplica a update/delete/rename sobre nodos existentes.
                if change.op is ChangeOp.CREATE:
                    if node is not None:
                        stale.append(change.path)  # ya existe: no se puede "crear"
                    continue
                if node is None:
                    stale.append(change.path)  # se quería modificar algo inexistente
                elif change.base_hash is not None and change.base_hash != node.content_hash:
                    stale.append(change.path)
        return stale, locked

    # ── Escritura / consolidación ─────────────────────────────────────────────
    async def apply(self, changes: list[FileChange], actor: str) -> int:
        """Aplica cambios de forma atómica y devuelve la nueva versión raíz."""
        now = time.time()
        async with self._lock:
            self._root_version += 1
            version = self._root_version
            for change in changes:
                if change.op is ChangeOp.DELETE:
                    self._nodes.pop(change.path, None)
                    continue
                if change.op is ChangeOp.RENAME and change.rename_to:
                    old = self._nodes.pop(change.path, None)
                    content_hash = old.content_hash if old else self.hash_content(None)
                    self._nodes[change.rename_to] = StateNode(
                        path=change.rename_to,
                        content_hash=content_hash,
                        version=version,
                        updated_by=actor,
                        updated_at=now,
                    )
                    continue
                # create / update
                self._nodes[change.path] = StateNode(
                    path=change.path,
                    content_hash=self.hash_content(change.proposed_content),
                    version=version,
                    updated_by=actor,
                    updated_at=now,
                )
            return version

    # ── Internos ───────────────────────────────────────────────────────────────
    def _ensure_node(self, path: str, owner: str, now: float) -> StateNode:
        node = StateNode(
            path=path,
            content_hash=self.hash_content(None),
            version=self._root_version,
            updated_by=owner,
            updated_at=now,
        )
        self._nodes[path] = node
        return node
