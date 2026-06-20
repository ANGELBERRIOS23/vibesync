"""Endpoint WebSocket de sincronización bidireccional (multi-repo).

Al conectar, el agente recibe el ``snapshot`` del árbol de SU proyecto antes de
tocar disco. Cada Intent se procesa contra ese árbol; las colisiones, el avance
de versión y la actividad se difunden a todos los IDEs del PROYECTO (incluido el
Mission Control), que así se actualiza en vivo.
"""
from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from vibesync.auth.jwt import InvalidTokenError
from vibesync.sync.protocol import (
    activity_message,
    collision_alert_message,
    error_message,
    intent_result_message,
    parse_client_message,
    snapshot_message,
    state_update_message,
)
from vibesync.sync.protocol import ServerMessage

router = APIRouter()


@router.websocket("/ws/agents")
async def agents_ws(websocket: WebSocket) -> None:
    state = websocket.app.state
    jwt_manager = state.jwt_manager
    connections = state.connections
    processor = state.processor

    # ── Handshake Zero-Trust: validar JWT (query `?token=` o header) ──────────
    token = websocket.query_params.get("token")
    if not token:
        auth = websocket.headers.get("authorization", "")
        token = auth[len("Bearer ") :].strip() if auth.startswith("Bearer ") else None
    if not token:
        await websocket.close(code=4401)
        return
    try:
        principal = jwt_manager.decode(token)
    except InvalidTokenError:
        await websocket.close(code=4401)
        return

    # Multi-repo: el árbol del proyecto del agente.
    tree = state.state_store.get(principal.project_id)

    async def bcast(message: ServerMessage) -> None:
        """Difunde al PROYECTO (o a la sesión si no hay project_id), salvo al emisor."""
        if principal.project_id:
            await connections.broadcast_to_project(principal.project_id, message, exclude=websocket)
        else:
            await connections.broadcast(principal.session_id, message, exclude=websocket)

    await connections.connect(websocket, principal)
    try:
        snapshot = await tree.snapshot()
        await connections.send(websocket, snapshot_message(_snapshot_dict(snapshot)))

        while True:
            raw = await websocket.receive_text()
            try:
                msg = parse_client_message(raw)
            except ValueError as exc:
                await connections.send(websocket, error_message(str(exc)))
                continue

            if msg.type == "ping":
                await connections.send(websocket, ServerMessage(type="pong"))
                continue
            if msg.type == "sync":
                snapshot = await tree.snapshot()
                await connections.send(websocket, snapshot_message(_snapshot_dict(snapshot)))
                continue
            if msg.type != "intent" or msg.intent is None:
                await connections.send(websocket, error_message(f"Tipo no soportado: {msg.type}"))
                continue

            # Intent: la identidad la fija el token (Zero-Trust).
            intent = msg.intent
            intent.session_id = principal.session_id
            before = tree.version
            result = await processor.process(intent, principal)
            await connections.send(websocket, intent_result_message(result.model_dump(mode="json")))

            # Actividad en vivo → Mission Control y demás IDEs del proyecto.
            await bcast(activity_message({
                "by": principal.subject, "agent_kind": principal.agent_kind,
                "kind": intent.kind.value, "status": result.status,
                "paths": [c.path for c in intent.changes],
            }))
            # Aviso de colisión.
            if result.report and result.report.has_conflict:
                await bcast(collision_alert_message({
                    "intent_id": result.intent_id, "severity": result.report.severity.value,
                    "paths": result.report.conflicting_paths,
                    "strategy": (result.resolution.strategy.value if result.resolution else None),
                    "by": principal.subject,
                }))
            # Si el árbol del proyecto avanzó (commit), sincronizar al resto.
            if tree.version != before:
                await bcast(state_update_message(tree.version, principal.subject))
                fresh = await tree.snapshot()
                await bcast(snapshot_message(_snapshot_dict(fresh)))

    except WebSocketDisconnect:
        pass
    finally:
        await connections.disconnect(websocket, principal)


def _snapshot_dict(snapshot) -> dict:
    return {"root_version": snapshot.root_version, "issued_at": snapshot.issued_at,
            "nodes": snapshot.nodes}
