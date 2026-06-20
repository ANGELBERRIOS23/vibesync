"""Mensajería: roles (admin vs watcher), umbral de severidad y gating de webhooks."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from vibesync.config import Settings, get_settings
from vibesync.events.schemas import EventType, WebhookEnvelope
from vibesync.main import create_app
from vibesync.notify import Notifier, RecipientStore
from vibesync.notify import commands


class FakeChannel:
    """Canal de prueba: captura envíos en vez de pegarle a la red."""

    name = "telegram"
    available = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send(self, address: str, text: str, *, buttons: list | None = None) -> bool:
        self.sent.append((address, text))
        return True


def _host_token(c: TestClient) -> str:
    return c.post("/auth/host", json={"subject": "host", "session_id": "s",
                  "project_id": "demo", "bootstrap_token": "change-me-bootstrap"}).json()["token"]


# ── RecipientStore: roles y gating de comandos ───────────────────────────────
def test_roles_y_is_admin():
    s = RecipientStore()
    a = s.add(channel="telegram", address="123", role="admin", added_by="host")
    s.add(channel="telegram", address="999", role="watcher")
    assert s.is_admin("telegram", "123")            # admin: puede comandar
    assert not s.is_admin("telegram", "999")         # watcher: solo recibe
    assert not s.is_admin("telegram", "000")         # desconocido: nada
    a2 = s.add(channel="telegram", address="123", role="watcher")  # dedup → degrada
    assert a2.recipient_id == a.recipient_id and not s.is_admin("telegram", "123")


def test_validacion_de_canal_y_direccion():
    s = RecipientStore()
    with pytest.raises(ValueError):
        s.add(channel="sms", address="x")            # canal inválido
    with pytest.raises(ValueError):
        s.add(channel="telegram", address="")        # dirección vacía


# ── Notifier: umbral de severidad + envío ────────────────────────────────────
def _notifier(min_sev: str = "moderate") -> tuple[Notifier, FakeChannel]:
    recips = RecipientStore()
    recips.add(channel="telegram", address="123", role="admin")
    settings = Settings(_env_file=None, telegram_bot_token="x", notify_min_severity=min_sev)
    n = Notifier(recipients=recips, settings=settings)
    fake = FakeChannel()
    n._channels["telegram"] = fake
    return n, fake


def test_notifica_cuando_supera_el_umbral():
    n, fake = _notifier()
    env = WebhookEnvelope(id="e1", event=EventType.COLLISION_DETECTED, created_at="t",
                          data={"severity": "severe", "project_id": "p",
                                "conflicting_paths": ["a.py"]})
    asyncio.run(n.on_event(env))
    assert len(fake.sent) == 1 and "a.py" in fake.sent[0][1]


def test_silencia_informativos_bajo_el_umbral():
    n, fake = _notifier()                             # umbral moderate
    env = WebhookEnvelope(id="e2", event=EventType.INTENT_COMMITTED, created_at="t",
                          data={"project_id": "p"})    # informativo (trivial)
    asyncio.run(n.on_event(env))
    assert fake.sent == []


def test_umbral_bajo_deja_pasar_informativos():
    n, fake = _notifier(min_sev="trivial")
    env = WebhookEnvelope(id="e3", event=EventType.PUSH_COMPLETED, created_at="t",
                          data={"project_id": "p"})
    asyncio.run(n.on_event(env))
    assert len(fake.sent) == 1


# ── Webhooks entrantes: secreto + rol admin (end-to-end) ─────────────────────
def test_recipients_host_only_y_telegram_inbound(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_TELEGRAM_BOT_TOKEN", "bot-tok")
    monkeypatch.setenv("VIBESYNC_TELEGRAM_WEBHOOK_SECRET", "s" * 20)
    get_settings.cache_clear()
    app = create_app()
    secret = {"X-Telegram-Bot-Api-Secret-Token": "s" * 20}
    try:
        with TestClient(app) as c:
            fake = FakeChannel()
            app.state.notifier._channels["telegram"] = fake
            H = {"authorization": f"Bearer {_host_token(c)}"}

            # El Host agrega un admin de Telegram.
            r = c.post("/integrations/recipients", headers=H,
                       json={"channel": "telegram", "address": "123", "role": "admin"})
            assert r.status_code == 200 and r.json()["role"] == "admin"

            # Un invitado (guest) NO puede gestionar destinatarios.
            code = c.post("/share", headers=H).json()["code"]
            guest = c.post(f"/join/{code}/accept").json()["token"]
            r = c.post("/integrations/recipients", headers={"authorization": f"Bearer {guest}"},
                       json={"channel": "telegram", "address": "456", "role": "admin"})
            assert r.status_code == 403

            # Secreto MALO → ignorado en silencio (sin reply).
            c.post("/integrations/telegram/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": "no"},
                   json={"message": {"chat": {"id": 123}, "text": "/status"}})
            assert fake.sent == []

            # Secreto OK + chat ADMIN → ejecuta comando y responde a ese chat.
            c.post("/integrations/telegram/webhook", headers=secret,
                   json={"message": {"chat": {"id": 123}, "text": "/status"}})
            assert len(fake.sent) == 1 and fake.sent[0][0] == "123"

            # Secreto OK + chat NO admin → ignorado (no crece).
            c.post("/integrations/telegram/webhook", headers=secret,
                   json={"message": {"chat": {"id": 999}, "text": "/status"}})
            assert len(fake.sent) == 1
    finally:
        get_settings.cache_clear()


def test_whatsapp_extract_y_verify(monkeypatch, tmp_path):
    from vibesync.api.routes.integrations import _extract_whatsapp
    body = {"entry": [{"changes": [{"value": {"messages": [
        {"from": "50211", "text": {"body": "/status"}}]}}]}]}
    assert _extract_whatsapp(body) == ("50211", "/status")
    assert _extract_whatsapp({"foo": 1}) == ("", "")     # forma inesperada → vacío

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_WHATSAPP_VERIFY_TOKEN", "tok42")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            ok = c.get("/integrations/whatsapp/webhook", params={
                "hub.mode": "subscribe", "hub.verify_token": "tok42", "hub.challenge": "99"})
            assert ok.status_code == 200 and ok.text == "99"
            bad = c.get("/integrations/whatsapp/webhook", params={
                "hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "99"})
            assert bad.status_code == 403
    finally:
        get_settings.cache_clear()


def test_comandos_son_solo_lectura(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        app = c.app
        assert "comandos" in commands.handle("/help", app=app).lower()
        assert "no reconocido" in commands.handle("/rm -rf /", app=app).lower()
        # Genera estado real con un commit y verifica que /status lo liste.
        H = {"authorization": f"Bearer {_host_token(c)}"}
        c.post("/intents", headers=H, json={"intent_id": "i1", "kind": "commit",
               "session_id": "x", "changes": [{"path": "a.py", "op": "create",
                                               "proposed_content": "x = 1\n"}]})
        assert "demo" in commands.handle("/status", app=app)
