"""Gestor de conexiones WebSocket por sesión y por proyecto.

Mantiene el registro de agentes conectados. Permite difundir:
  * por SESIÓN: actualizaciones del árbol entre agentes de una misma sesión, y
  * por PROYECTO: avisos de git (auto-pull) a todos los IDEs de un proyecto,
    aunque estén en sesiones distintas.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict

from fastapi import WebSocket

from vibesync.models.schemas import Principal
from vibesync.sync.protocol import ServerMessage


class ConnectionManager:
    def __init__(self) -> None:
        # session_id → { websocket: principal }
        self._sessions: dict[str, dict[WebSocket, Principal]] = defaultdict(dict)
        # project_id → { websocket }
        self._by_project: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, principal: Principal) -> None:
        await ws.accept()
        async with self._lock:
            self._sessions[principal.session_id][ws] = principal
            if principal.project_id:
                self._by_project[principal.project_id].add(ws)

    async def disconnect(self, ws: WebSocket, principal: Principal) -> None:
        async with self._lock:
            conns = self._sessions.get(principal.session_id)
            if conns:
                conns.pop(ws, None)
                if not conns:
                    self._sessions.pop(principal.session_id, None)
            if principal.project_id:
                proj = self._by_project.get(principal.project_id)
                if proj:
                    proj.discard(ws)
                    if not proj:
                        self._by_project.pop(principal.project_id, None)

    async def send(self, ws: WebSocket, message: ServerMessage) -> None:
        await ws.send_text(message.dump())

    async def broadcast(
        self, session_id: str, message: ServerMessage, *, exclude: WebSocket | None = None
    ) -> None:
        """Difunde a todos los agentes de la SESIÓN (opcionalmente excluyendo uno)."""
        async with self._lock:
            targets = [ws for ws in self._sessions.get(session_id, {}) if ws is not exclude]
        await self._send_all(targets, message)

    async def broadcast_to_project(
        self, project_id: str, message: ServerMessage, *, exclude: WebSocket | None = None
    ) -> int:
        """Difunde a todos los IDEs del PROYECTO. Devuelve a cuántos llegó."""
        async with self._lock:
            targets = [ws for ws in self._by_project.get(project_id, set()) if ws is not exclude]
        return await self._send_all(targets, message)

    async def _send_all(self, targets: list[WebSocket], message: ServerMessage) -> int:
        text = message.dump()
        results = await asyncio.gather(
            *(ws.send_text(text) for ws in targets), return_exceptions=True
        )
        dead = [ws for ws, res in zip(targets, results) if isinstance(res, Exception)]
        if dead:
            await self._drop(dead)
        return len(targets) - len(dead)

    async def _drop(self, sockets: list[WebSocket]) -> None:
        """Elimina sockets muertos de todos los índices (best-effort)."""
        async with self._lock:
            for ws in sockets:
                for conns in self._sessions.values():
                    conns.pop(ws, None)
                for proj in self._by_project.values():
                    proj.discard(ws)
            self._sessions = defaultdict(dict, {k: v for k, v in self._sessions.items() if v})
            self._by_project = defaultdict(set, {k: v for k, v in self._by_project.items() if v})

    def count(self, session_id: str) -> int:
        return len(self._sessions.get(session_id, {}))

    def project_count(self, project_id: str) -> int:
        return len(self._by_project.get(project_id, set()))
