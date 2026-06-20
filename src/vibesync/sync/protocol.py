"""Protocolo de mensajes del WebSocket de sincronización.

Mensajes cliente→servidor (``type``):
  * ``sync``   — solicita el snapshot vigente del árbol.
  * ``intent`` — envía un Intent (reserve/propose/commit/release).
  * ``ping``   — keepalive.

Mensajes servidor→cliente (``type``):
  * ``snapshot``      — árbol de estado vigente (entregado ANTES de tocar disco).
  * ``intent_result`` — resultado del procesamiento de un Intent.
  * ``state_update``  — notificación broadcast de nueva versión del árbol.
  * ``error`` / ``pong``.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ValidationError

from vibesync.models.schemas import Intent


class ClientMessage(BaseModel):
    type: str
    intent: Intent | None = None


class ServerMessage(BaseModel):
    type: str
    payload: dict[str, Any] = {}

    def dump(self) -> str:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False)


def parse_client_message(raw: str) -> ClientMessage:
    """Parsea y valida un frame entrante; lanza ``ValueError`` si es inválido."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido: {exc}") from exc
    try:
        return ClientMessage.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"Mensaje inválido: {exc}") from exc


# ── Builders de mensajes salientes ──────────────────────────────────────────
def snapshot_message(snapshot_dict: dict) -> ServerMessage:
    return ServerMessage(type="snapshot", payload=snapshot_dict)


def intent_result_message(result_dict: dict) -> ServerMessage:
    return ServerMessage(type="intent_result", payload=result_dict)


def state_update_message(version: int, by: str) -> ServerMessage:
    return ServerMessage(type="state_update", payload={"root_version": version, "by": by})


def git_update_message(project_id: str, commit: str, ref: str, subject: str, version: int) -> ServerMessage:
    """Aviso de que el proyecto avanzó en Git → el IDE debe auto-actualizarse."""
    return ServerMessage(type="git_update", payload={
        "project_id": project_id, "commit": commit, "ref": ref,
        "subject": subject, "version": version,
    })


def files_changed_message(version: int, files: dict[str, str], deletes: list[str],
                          by: str) -> ServerMessage:
    """Cambios consolidados (con contenido) para sync en vivo de archivos.

    El daemon ``vibesync-live`` los escribe en disco al instante — así los cambios
    aparecen en tiempo real en todas las copias, sin importar el IDE.
    """
    return ServerMessage(type="files_changed", payload={
        "version": version, "files": files, "deletes": deletes, "by": by})


def collision_alert_message(detail: dict) -> ServerMessage:
    """Aviso de colisión directo al dev en su IDE (además de los webhooks a n8n)."""
    return ServerMessage(type="collision_alert", payload=detail)


def activity_message(detail: dict) -> ServerMessage:
    """Pulso de actividad para el Mission Control (intents en vivo)."""
    return ServerMessage(type="activity", payload=detail)


def error_message(detail: str) -> ServerMessage:
    return ServerMessage(type="error", payload={"detail": detail})
