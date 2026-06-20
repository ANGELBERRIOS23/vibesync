"""Notificador central: avisa por Telegram/WhatsApp/webhook ante eventos.

Se suscribe al :class:`EventDispatcher`; cuando ocurre algo notable (colisión,
anomalía, hallazgo de seguridad, push, fusión fallida) formatea un mensaje y lo
manda a los destinatarios cuyo umbral de severidad se cumpla. TODOS los roles
reciben avisos; solo los *admin* pueden además comandar al agente (ver
``notify/commands.py``).
"""
from __future__ import annotations

import html

from vibesync.config import Settings
from vibesync.events.schemas import EventType, WebhookEnvelope
from vibesync.notify.channels import TelegramChannel, WebhookChannel, WhatsAppChannel
from vibesync.notify.recipients import Recipient, RecipientStore

# Orden de severidad para el umbral (mayor = más grave).
_SEV_RANK = {"none": 0, "trivial": 1, "simple": 2, "moderate": 3, "severe": 4}

# Severidad efectiva por tipo de evento. ``None`` ⇒ usar la del payload. Los
# informativos quedan bajos y el umbral por defecto ("moderate") los silencia.
_EVENT_SEV: dict[EventType, str | None] = {
    EventType.COLLISION_DETECTED: None,
    EventType.ANOMALY_DETECTED: None,
    EventType.MERGE_FAILED: "severe",
    EventType.SANDBOX_REJECTED: "severe",
    EventType.COLLISION_RESOLVED: "simple",
    EventType.INTENT_COMMITTED: "trivial",
    EventType.PUSH_COMPLETED: "simple",
    EventType.MERGE_VERIFIED: "trivial",
    EventType.APPROVAL_REQUIRED: None,     # del payload ("severe") — siempre avisa
    EventType.APPROVAL_RESOLVED: "simple",
    EventType.COST_ALERT: None,            # del payload
    EventType.TASK_UPDATED: None,          # del payload ("simple")
}

_EMOJI: dict[EventType, str] = {
    EventType.COLLISION_DETECTED: "⚠️",
    EventType.COLLISION_RESOLVED: "✅",
    EventType.ANOMALY_DETECTED: "🚨",
    EventType.SANDBOX_REJECTED: "🛡️",
    EventType.MERGE_FAILED: "❌",
    EventType.MERGE_VERIFIED: "✅",
    EventType.INTENT_COMMITTED: "📦",
    EventType.PUSH_COMPLETED: "🚀",
    EventType.APPROVAL_REQUIRED: "🔐",
    EventType.APPROVAL_RESOLVED: "🔓",
    EventType.COST_ALERT: "💸",
    EventType.TASK_UPDATED: "🗂️",
}


def _esc(value: object) -> str:
    return html.escape(str(value), quote=False)


class Notifier:
    def __init__(self, *, recipients: RecipientStore, settings: Settings) -> None:
        self._recipients = recipients
        self._min = (settings.notify_min_severity or "moderate").lower()
        self._channels = {
            "telegram": TelegramChannel(settings.telegram_bot_token),
            "whatsapp": WhatsAppChannel(settings.whatsapp_token, settings.whatsapp_phone_id,
                                        settings.whatsapp_api_version),
            "webhook": WebhookChannel(),
        }

    # ── Suscriptor del dispatcher ──────────────────────────────────────────────
    async def on_event(self, envelope: WebhookEnvelope) -> None:
        sev = self._severity_of(envelope)
        if _SEV_RANK.get(sev, 0) < _SEV_RANK.get(self._min, 3):
            return
        data = envelope.data or {}
        buttons = self._buttons_for(envelope)
        await self._broadcast(self._format(envelope, sev),
                              project_id=data.get("project_id"), buttons=buttons)

    # ── Envío ──────────────────────────────────────────────────────────────────
    async def notify_all(self, text: str, *, project_id: str | None = None) -> int:
        return await self._broadcast(text, project_id=project_id)

    async def send_to(self, recipient: Recipient, text: str, *, buttons: list | None = None) -> bool:
        return await self.send_via(recipient.channel, recipient.address, text, buttons=buttons)

    async def send_via(self, channel: str, address: str, text: str,
                       *, buttons: list | None = None) -> bool:
        """Envía por (canal, dirección) explícitos — p. ej. responder a un comando."""
        ch = self._channels.get(channel)
        if ch is None or not ch.available:
            return False
        try:
            return await ch.send(address, text, buttons=buttons)
        except Exception:  # noqa: BLE001 - un canal caído no debe tumbar el resto
            return False

    async def _broadcast(self, text: str, *, project_id: str | None = None,
                         buttons: list | None = None) -> int:
        sent = 0
        for r in self._recipients.list(project_id=project_id):
            # Los botones inline (aprobar/rechazar) solo a admins; watchers solo ven.
            btns = buttons if r.role == "admin" else None
            if await self.send_to(r, text, buttons=btns):
                sent += 1
        return sent

    def _buttons_for(self, env: WebhookEnvelope) -> list | None:
        """Botones inline para Telegram en eventos accionables (aprobaciones)."""
        if env.event is EventType.APPROVAL_REQUIRED:
            aid = (env.data or {}).get("approval_id")
            if aid:
                return [[{"text": "✅ Aprobar", "callback_data": f"ap:approve:{aid}"},
                         {"text": "❌ Rechazar", "callback_data": f"ap:reject:{aid}"}]]
        return None

    async def answer_callback(self, channel: str, callback_id: str, text: str = "") -> None:
        """Cierra el spinner de un botón inline (Telegram). No-op en otros canales."""
        ch = self._channels.get(channel)
        if ch is not None and ch.available and hasattr(ch, "answer_callback"):
            try:
                await ch.answer_callback(callback_id, text)
            except Exception:  # noqa: BLE001
                pass

    def channel_status(self) -> dict[str, bool]:
        return {name: ch.available for name, ch in self._channels.items()}

    # ── Auxiliares ──────────────────────────────────────────────────────────────
    def _severity_of(self, env: WebhookEnvelope) -> str:
        fixed = _EVENT_SEV.get(env.event, "moderate")
        if fixed is not None:
            return fixed
        return str((env.data or {}).get("severity", "moderate")).lower()

    def _format(self, env: WebhookEnvelope, sev: str) -> str:
        d = env.data or {}
        emoji = _EMOJI.get(env.event, "•")
        lines = [f"{emoji} <b>VibeSync · {_esc(env.event.value)}</b>"]
        if d.get("project_id"):
            lines.append(f"📁 <code>{_esc(d['project_id'])}</code> · severidad <b>{_esc(sev)}</b>")
        else:
            lines.append(f"severidad <b>{_esc(sev)}</b>")
        paths = d.get("conflicting_paths") or d.get("files") or []
        if paths:
            lines.append("archivos: " + ", ".join(f"<code>{_esc(p)}</code>" for p in paths[:6]))
        signals = d.get("signals") or []
        if signals:
            lines.append("· " + "; ".join(_esc(s) for s in signals[:4]))
        actor = d.get("actor") or {}
        if isinstance(actor, dict) and actor.get("subject"):
            lines.append(f"por: {_esc(actor['subject'])}")
        if d.get("detail"):
            lines.append(_esc(str(d["detail"])[:300]))
        return "\n".join(lines)
