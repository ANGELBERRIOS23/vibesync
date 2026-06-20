"""Destinatarios de notificaciones con control de rol (Zero-Trust).

El Host registra a quién avisar y por qué canal. Hay dos roles:

* ``admin``   — recibe notificaciones **y** puede DARLE ÓRDENES al agente central
                (comandos por Telegram/WhatsApp). Pensado para el dueño.
* ``watcher`` — SOLO recibe notificaciones; no puede comandar nada.

Así el host agrega teléfonos/chats para avisar a varias personas, pero solo los
admins pueden pedirle cosas al agente (los demás, nunca) — justo lo pedido.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass

CHANNELS = ("telegram", "whatsapp", "webhook")
ROLES = ("admin", "watcher")


def _mask(address: str) -> str:
    """Oculta el grueso de una dirección (teléfono/chat_id) para logs/respuestas."""
    if len(address) <= 4:
        return "•" * len(address)
    return address[:2] + "•" * (len(address) - 4) + address[-2:]


@dataclass
class Recipient:
    recipient_id: str
    channel: str                    # telegram | whatsapp | webhook
    address: str                    # chat_id | teléfono E.164 | URL del webhook
    role: str                       # admin | watcher
    label: str = ""
    project_id: str | None = None   # None = todos los proyectos
    added_by: str = ""
    at: float = 0.0

    def to_dict(self, *, mask: bool = False) -> dict:
        d = asdict(self)
        if mask:
            d["address"] = _mask(self.address)
        return d


class RecipientStore:
    """Almacén en memoria de destinatarios (lo administra solo el Host)."""

    def __init__(self) -> None:
        self._items: dict[str, Recipient] = {}

    def add(self, *, channel: str, address: str, role: str = "watcher", label: str = "",
            project_id: str | None = None, added_by: str = "") -> Recipient:
        channel = (channel or "").lower().strip()
        role = (role or "watcher").lower().strip()
        address = (address or "").strip()
        if channel not in CHANNELS:
            raise ValueError(f"Canal inválido: {channel!r}. Usa: {', '.join(CHANNELS)}")
        if role not in ROLES:
            raise ValueError(f"Rol inválido: {role!r}. Usa: {', '.join(ROLES)}")
        if not address:
            raise ValueError("La dirección (chat_id / teléfono / URL) no puede ir vacía.")
        # Mismo canal+dirección ⇒ actualiza en vez de duplicar.
        for r in self._items.values():
            if r.channel == channel and r.address == address:
                r.role, r.label, r.project_id = role, label or r.label, project_id
                return r
        rec = Recipient(recipient_id=uuid.uuid4().hex[:12], channel=channel, address=address,
                        role=role, label=label, project_id=project_id, added_by=added_by,
                        at=time.time())
        self._items[rec.recipient_id] = rec
        return rec

    def remove(self, recipient_id: str) -> bool:
        return self._items.pop(recipient_id, None) is not None

    def get(self, recipient_id: str) -> Recipient | None:
        return self._items.get(recipient_id)

    def list(self, *, project_id: str | None = None) -> list[Recipient]:
        out = list(self._items.values())
        if project_id is not None:           # incluye los globales (project_id None)
            out = [r for r in out if r.project_id in (None, project_id)]
        return sorted(out, key=lambda r: r.at)

    def is_admin(self, channel: str, address: str) -> bool:
        """¿La (canal, dirección) entrante es de un admin? (gating de comandos)."""
        channel = (channel or "").lower().strip()
        address = str(address or "").strip()
        return any(r.channel == channel and r.address == address and r.role == "admin"
                   for r in self._items.values())

    def snapshot(self) -> dict:
        return {rid: asdict(r) for rid, r in self._items.items()}

    def restore(self, data: dict) -> None:
        self._items = {rid: Recipient(**d) for rid, d in (data or {}).items()}
