"""Integraciones de mensajería: destinatarios + webhooks entrantes.

* ``/integrations/recipients``  — alta/baja/listado de destinatarios. **Host-only**
  (solo el dueño agrega teléfonos/chats y decide quién es admin).
* ``/integrations/test``        — manda una notificación de prueba (host-only).
* ``/integrations/telegram/webhook`` — entrada de Telegram. PÚBLICA pero verificada
  con el *secret token* que Telegram reenvía; solo los chats de un **admin**
  pueden ejecutar comandos.
* ``/integrations/whatsapp/webhook`` — handshake (GET) + mensajes (POST) de
  WhatsApp Cloud; comandos solo para teléfonos **admin**.

Seguridad: gating por rol, verificación de secreto en tiempo constante, y jamás
se loguean tokens ni se filtra si una dirección existe.
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.notify import commands
from vibesync.remote import control

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _require_host(request: Request):
    principal = get_principal(request)
    if principal.role != "host":
        raise HTTPException(status_code=403, detail="Solo el Host puede gestionar destinatarios.")
    return principal


# ── Gestión de destinatarios (host-only) ─────────────────────────────────────
class RecipientIn(BaseModel):
    channel: str                    # telegram | whatsapp | webhook
    address: str                    # chat_id | teléfono E.164 | URL
    role: str = "watcher"           # admin | watcher
    label: str = ""
    project_id: str | None = None   # None = todos los proyectos


@router.post("/recipients")
def add_recipient(body: RecipientIn, request: Request):
    principal = _require_host(request)
    try:
        rec = request.app.state.recipients.add(
            channel=body.channel, address=body.address, role=body.role,
            label=body.label, project_id=body.project_id, added_by=principal.subject)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return rec.to_dict()


@router.get("/recipients")
def list_recipients(request: Request, project_id: str | None = None):
    _require_host(request)
    items = request.app.state.recipients.list(project_id=project_id)
    notifier = getattr(request.app.state, "notifier", None)
    return {
        "recipients": [r.to_dict() for r in items],
        "channels": notifier.channel_status() if notifier else {},
    }


@router.delete("/recipients/{recipient_id}")
def remove_recipient(recipient_id: str, request: Request):
    _require_host(request)
    if not request.app.state.recipients.remove(recipient_id):
        raise HTTPException(status_code=404, detail="Destinatario no encontrado.")
    return {"removed": recipient_id}


class NotifyIn(BaseModel):
    text: str = "✅ Prueba de VibeSync: la mensajería funciona."
    project_id: str | None = None


@router.post("/notify")
async def notify(body: NotifyIn, request: Request):
    """Difunde un mensaje del agente central a los destinatarios (host-only).

    Con el texto por defecto sirve además como prueba de conectividad de canales.
    """
    _require_host(request)
    notifier = getattr(request.app.state, "notifier", None)
    if notifier is None:
        raise HTTPException(status_code=503, detail="Notificador no inicializado.")
    sent = await notifier.notify_all(body.text, project_id=body.project_id)
    return {"sent": sent, "channels": notifier.channel_status()}


@router.post("/standup")
async def standup(request: Request):
    """Compone y difunde un resumen (estado, gasto, pendientes, hallazgos). Host-only.

    Pensado para llamarse por cron (CI/n8n) — un standup diario a tu chat.
    """
    _require_host(request)
    notifier = getattr(request.app.state, "notifier", None)
    if notifier is None:
        raise HTTPException(status_code=503, detail="Notificador no inicializado.")
    text = commands.build_standup(request.app)
    sent = await notifier.notify_all(text)
    return {"sent": sent, "summary": text}


# ── Webhook entrante de Telegram (público, verificado por secreto) ────────────
@router.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    settings = request.app.state.settings
    secret = settings.telegram_webhook_secret
    # Sin secreto configurado NO aceptamos comandos (evita inyección de "admin").
    header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not secret or not hmac.compare_digest(header, secret):
        # 200 silencioso: no revelamos por qué (evita sondeo).
        return {"ok": True}
    update = await request.json()
    notifier = getattr(request.app.state, "notifier", None)

    # a) Botón inline pulsado (aprobar/rechazar). Autoriza por el usuario que pulsa.
    cq = (update or {}).get("callback_query")
    if cq:
        from_id = str(((cq.get("from") or {}).get("id")) or "")
        data = cq.get("data") or ""
        chat_id = str((((cq.get("message") or {}).get("chat") or {}).get("id")) or from_id)
        if data.startswith("ap:") and request.app.state.recipients.is_admin("telegram", from_id):
            _, decision, aid = data.split(":", 2)
            text = f"/{'approve' if decision == 'approve' else 'reject'} {aid}"
            reply = await control.handle_inbound(request.app, channel="telegram",
                                                 address=from_id, text=text)
            if notifier is not None:
                await notifier.answer_callback("telegram", cq.get("id", ""), "Listo")
                await notifier.send_via("telegram", chat_id, reply)
        elif notifier is not None:
            await notifier.answer_callback("telegram", cq.get("id", ""), "No autorizado")
        return {"ok": True}

    # b) Mensaje normal.
    msg = (update or {}).get("message") or (update or {}).get("edited_message") or {}
    chat_id = str(((msg.get("chat") or {}).get("id")) or "")
    text = msg.get("text") or ""
    if not chat_id or not text:
        return {"ok": True}
    # Gating: solo un admin registrado en Telegram puede comandar/dirigir.
    if not request.app.state.recipients.is_admin("telegram", chat_id):
        return {"ok": True}
    reply = await control.handle_inbound(request.app, channel="telegram",
                                         address=chat_id, text=text)
    if notifier is not None:
        await notifier.send_via("telegram", chat_id, reply)
    return {"ok": True}


# ── Webhook entrante de WhatsApp Cloud (handshake GET + mensajes POST) ────────
@router.get("/whatsapp/webhook")
def whatsapp_verify(request: Request):
    """Handshake de verificación de Meta (responde el challenge si el token cuadra)."""
    params = request.query_params
    token = request.app.state.settings.whatsapp_verify_token
    if (params.get("hub.mode") == "subscribe" and token
            and hmac.compare_digest(params.get("hub.verify_token", ""), token)):
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="Verificación inválida.")


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(request: Request):
    body = await request.json()
    phone, text = _extract_whatsapp(body)
    if not phone or not text:
        return {"ok": True}
    if not request.app.state.recipients.is_admin("whatsapp", phone):
        return {"ok": True}
    reply = await control.handle_inbound(request.app, channel="whatsapp",
                                         address=phone, text=text)
    notifier = getattr(request.app.state, "notifier", None)
    if notifier is not None:
        await notifier.send_via("whatsapp", phone, reply)
    return {"ok": True}


def _extract_whatsapp(body: dict) -> tuple[str, str]:
    """Saca (teléfono, texto) del payload de WhatsApp Cloud (tolerante a forma)."""
    try:
        value = body["entry"][0]["changes"][0]["value"]
        message = value["messages"][0]
        return str(message.get("from", "")), (message.get("text") or {}).get("body", "")
    except (KeyError, IndexError, TypeError):
        return "", ""
