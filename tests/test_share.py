"""Pruebas del share link: invitaciones + flujo completo (generar → canjear → trabajar)."""
from fastapi.testclient import TestClient

from vibesync.invites import InviteStore
from vibesync.main import create_app


def test_invite_expiry_y_usos():
    s = InviteStore()
    inv = s.create(project_id="p", host_url="http://h", repo_remote=None, trunk="main",
                   created_by="a", ttl=100, max_uses=2)
    assert s.consume(inv.code) is not None
    assert s.consume(inv.code) is not None
    assert s.consume(inv.code) is None                 # usos agotados
    expired = s.create(project_id="p", host_url="http://h", repo_remote=None, trunk="main",
                       created_by="a", ttl=-1)
    assert s.consume(expired.code) is None             # expirado


def test_share_flow_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                         # no ensuciar el repo
    with TestClient(create_app()) as c:
        host = c.post("/auth/host", json={"subject": "host", "session_id": "s",
                      "project_id": "demo", "bootstrap_token": "change-me-bootstrap"}).json()["token"]
        # 1) el host genera el link
        sh = c.post("/share", headers={"authorization": f"Bearer {host}"}).json()
        assert sh["project_id"] == "demo" and sh["join_url"].endswith("/join/" + sh["code"])
        assert sh["vscode_uri"].startswith("vscode://angelberrios.vibesync/join")

        # 2) la página de join responde (lo que abre el invitado)
        page = c.get(f"/join/{sh['code']}")
        assert page.status_code == 200 and "Abrir en VS Code" in page.text

        # 3) la extensión canjea el código → obtiene token + datos del proyecto
        acc = c.post(f"/join/{sh['code']}/accept").json()
        assert acc["project_id"] == "demo" and acc["token"] and acc["host_url"]

        # 4) con ese token, el invitado YA puede mandar cambios al proyecto
        r = c.post("/intents", headers={"authorization": f"Bearer {acc['token']}"},
                   json={"intent_id": "i1", "kind": "commit", "session_id": "x",
                         "changes": [{"path": "hola.py", "op": "create",
                                      "proposed_content": "x = 1\n"}]})
        assert r.json()["status"] == "committed"
