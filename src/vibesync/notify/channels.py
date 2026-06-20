"""Canales de salida (Telegram, WhatsApp Cloud API, webhook genérico).

Todos cumplen ``send(address, text) -> bool``. Los tokens viven solo aquí y
NUNCA se serializan ni se loguean (requisito de seguridad).
"""
from __future__ import annotations

import httpx

_TIMEOUT = 15.0


class Channel:
    name = "channel"
    available = False

    async def send(self, address: str, text: str, *, buttons: list | None = None) -> bool:  # noqa: ARG002
        raise NotImplementedError  # pragma: no cover - interfaz


class TelegramChannel(Channel):
    """Bot API oficial de Telegram (``sendMessage``)."""

    name = "telegram"

    def __init__(self, bot_token: str | None) -> None:
        self._token = bot_token or ""

    @property
    def available(self) -> bool:
        return bool(self._token)

    async def send(self, address: str, text: str, *, buttons: list | None = None) -> bool:
        if not self.available:
            return False
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        payload = {"chat_id": address, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        if buttons:  # botones inline: [[{"text":..,"callback_data":..}, ...], ...]
            payload["reply_markup"] = {"inline_keyboard": buttons}
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.post(url, json=payload)
        return r.status_code < 300

    async def answer_callback(self, callback_id: str, text: str = "") -> bool:
        """Cierra el spinner del botón inline pulsado (UX)."""
        if not self.available:
            return False
        url = f"https://api.telegram.org/bot{self._token}/answerCallbackQuery"
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.post(url, json={"callback_query_id": callback_id, "text": text})
        return r.status_code < 300


class WhatsAppChannel(Channel):
    """WhatsApp Cloud API oficial (Meta Graph)."""

    name = "whatsapp"

    def __init__(self, token: str | None, phone_id: str | None,
                 api_version: str = "v21.0") -> None:
        self._token = token or ""
        self._phone_id = phone_id or ""
        self._ver = api_version or "v21.0"

    @property
    def available(self) -> bool:
        return bool(self._token and self._phone_id)

    async def send(self, address: str, text: str, *, buttons: list | None = None) -> bool:  # noqa: ARG002
        if not self.available:
            return False
        url = f"https://graph.facebook.com/{self._ver}/{self._phone_id}/messages"
        headers = {"Authorization": f"Bearer {self._token}"}
        # WhatsApp Cloud no usa botones inline tipo Telegram; el texto ya trae
        # las instrucciones (/approve <id>). Mandamos texto plano.
        payload = {"messaging_product": "whatsapp", "to": address, "type": "text",
                   "text": {"body": text, "preview_url": False}}
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.post(url, json=payload, headers=headers)
        return r.status_code < 300


class WebhookChannel(Channel):
    """Canal genérico: hace POST ``{"text": ...}`` a una URL arbitraria.

    Pensado para puentes NO oficiales (p. ej. openwa) sin acoplarnos a ellos: tú
    corres el puente, pones su URL como ``address`` del destinatario y el puente
    decide a quién entrega. Va **bajo tu propio riesgo** — los puentes no
    oficiales de WhatsApp pueden violar sus Términos de Servicio.
    """

    name = "webhook"
    available = True

    async def send(self, address: str, text: str, *, buttons: list | None = None) -> bool:  # noqa: ARG002
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.post(address, json={"text": text, "source": "vibesync"})
        return r.status_code < 300
