"""Remote-control: aprobaciones (HITL), detección de secretos y tareas dirigibles."""
from fastapi.testclient import TestClient

from vibesync.config import get_settings
from vibesync.main import create_app


class FakeTelegram:
    name = "telegram"
    available = True

    def __init__(self):
        self.sent = []

    async def send(self, address, text, *, buttons=None):
        self.sent.append((address, text, buttons))
        return True

    async def answer_callback(self, *a, **k):
        return True


def _host(c, project_id="demo"):
    return c.post("/auth/host", json={"subject": "host", "session_id": "s",
                  "project_id": project_id, "bootstrap_token": "change-me-bootstrap"}).json()["token"]


def _commit(c, token, path, content, iid="i1"):
    return c.post("/intents", headers={"authorization": f"Bearer {token}"},
                  json={"intent_id": iid, "kind": "commit", "session_id": "x",
                        "changes": [{"path": path, "op": "create", "proposed_content": content}]})


def test_secreto_y_ruta_protegida_retienen_para_aprobacion(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_PROTECTED_PATHS", "vault.py")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            tok = _host(c)
            # 1) Ruta protegida → retenido.
            r = _commit(c, tok, "vault.py", "x = 1\n", iid="i1").json()
            assert r["status"] == "awaiting_approval" and "aprobación" in (r["detail"] or "").lower()
            # 2) Archivo con un secreto → retenido aunque la ruta no sea protegida.
            r2 = _commit(c, tok, "creds.env", "OPENAI_API_KEY=sk-aBcDeFgHiJkLmNoPqRsTuV\n",
                         iid="i2").json()
            assert r2["status"] == "awaiting_approval"
            pend = c.get("/approvals", headers={"authorization": f"Bearer {tok}"}).json()["approvals"]
            assert len(pend) == 2
            reasons = " ".join(sum((a["reasons"] for a in pend), []))
            assert "protegidas" in reasons and "secreto" in reasons
    finally:
        get_settings.cache_clear()


def test_aprobar_aplica_y_rechazar_descarta(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_PROTECTED_PATHS", "vault.py")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            tok = _host(c)
            H = {"authorization": f"Bearer {tok}"}
            a1 = _commit(c, tok, "vault.py", "secreto = 1\n", iid="i1").json()
            v_before = a1["root_version"]
            aid = c.get("/approvals", headers=H).json()["approvals"][0]["approval_id"]
            # Aprobar → consolida (sube versión).
            res = c.post(f"/approvals/{aid}/decide", headers=H, json={"approved": True}).json()
            assert res["status"] == "approved" and res["version"] > v_before
            # No se puede re-resolver.
            again = c.post(f"/approvals/{aid}/decide", headers=H, json={"approved": True})
            assert again.status_code == 404

            a2 = _commit(c, tok, "vault.py", "otra = 2\n", iid="i2").json()
            aid2 = [a for a in c.get("/approvals", headers=H).json()["approvals"]
                    if a["status"] == "pending"][0]["approval_id"]
            rej = c.post(f"/approvals/{aid2}/decide", headers=H, json={"approved": False}).json()
            assert rej["status"] == "rejected"
    finally:
        get_settings.cache_clear()


def test_flujo_de_tarea_worker(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        H = {"authorization": f"Bearer {_host(c, 'repoX')}"}
        t = c.post("/tasks", headers=H, json={"instruction": "agrega login OAuth",
                                              "project_id": "repoX"}).json()
        assert t["status"] == "queued" and t["thread"][0]["text"] == "agrega login OAuth"
        # Worker reclama la siguiente.
        claimed = c.post("/tasks/claim-next", headers=H, json={"project_id": "repoX"}).json()["task"]
        assert claimed["task_id"] == t["task_id"] and claimed["status"] == "working"
        # Worker reporta avance y cierra.
        c.post(f"/tasks/{t['task_id']}/progress", headers=H,
               json={"text": "implementado", "status": "done", "result": "PR #1"})
        got = c.get(f"/tasks/{t['task_id']}", headers=H).json()
        assert got["status"] == "done" and got["result"] == "PR #1"
        # Ya no hay nada en cola.
        assert c.post("/tasks/claim-next", headers=H, json={"project_id": "repoX"}).json()["task"] is None


def test_inbound_libre_crea_tarea_y_approve_por_chat(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_PROTECTED_PATHS", "vault.py")
    monkeypatch.setenv("VIBESYNC_TELEGRAM_BOT_TOKEN", "bot")
    monkeypatch.setenv("VIBESYNC_TELEGRAM_WEBHOOK_SECRET", "s" * 20)
    get_settings.cache_clear()
    app = create_app()
    secret = {"X-Telegram-Bot-Api-Secret-Token": "s" * 20}
    try:
        with TestClient(app) as c:
            app.state.notifier._channels["telegram"] = FakeTelegram()
            H = {"authorization": f"Bearer {_host(c)}"}
            c.post("/integrations/recipients", headers=H,
                   json={"channel": "telegram", "address": "777", "role": "admin",
                         "project_id": "demo"})

            # Texto libre del admin → crea una tarea (en el proyecto del destinatario).
            c.post("/integrations/telegram/webhook", headers=secret,
                   json={"message": {"chat": {"id": 777}, "text": "arregla el login roto"}})
            tasks = c.get("/tasks", headers=H).json()["tasks"]
            assert any("login" in t["title"] for t in tasks)

            # Genera una aprobación y resuélvela por chat con /approve <id>.
            _commit(c, _host(c), "vault.py", "z = 1\n", iid="iZ")
            aid = c.get("/approvals", headers=H).json()["approvals"][0]["approval_id"]
            c.post("/integrations/telegram/webhook", headers=secret,
                   json={"message": {"chat": {"id": 777}, "text": f"/approve {aid}"}})
            ap = request_approval(c, H, aid)
            assert ap["status"] == "approved"
    finally:
        get_settings.cache_clear()


def request_approval(c, headers, aid):
    for a in c.get("/approvals", headers=headers, params={"status": ""}).json()["approvals"]:
        if a["approval_id"] == aid:
            return a
    return {}
