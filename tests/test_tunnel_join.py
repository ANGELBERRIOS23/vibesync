"""Túnel integrado, CORS al exponerse y cliente de unión cross-plataforma."""
from fastapi.testclient import TestClient

from vibesync.config import Settings
from vibesync.main import create_app
from vibesync.tunnel import _URL_RE, _asset


def test_regex_detecta_url_de_cloudflared():
    line = ("2026-06-19 |  https://nursing-setup-phenomenon-radio.trycloudflare.com  "
            "|  Your quick Tunnel")
    m = _URL_RE.search(line)
    assert m and m.group(0) == "https://nursing-setup-phenomenon-radio.trycloudflare.com"


def test_asset_por_plataforma():
    a = _asset()  # depende del SO actual, pero siempre nombra cloudflared
    assert a.startswith("cloudflared-") and ("darwin" in a or "linux" in a or "windows" in a)


def test_cors_se_restringe_al_exponerse():
    local = Settings(_env_file=None)                       # localhost, CORS *
    assert local.effective_cors_origins() == ["*"] and not local.is_exposed
    pub = Settings(_env_file=None, public_url="https://x.trycloudflare.com")
    assert pub.is_exposed and pub.effective_cors_origins() == ["https://x.trycloudflare.com"]
    tun = Settings(_env_file=None, tunnel=True)            # flag túnel ⇒ expuesto
    assert tun.is_exposed
    custom = Settings(_env_file=None, public_url="https://x.com",
                      cors_origins=["https://mi-dominio.com"])
    assert custom.effective_cors_origins() == ["https://mi-dominio.com"]   # respeta lo explícito


def test_aviso_de_exposicion():
    assert any("EXPUESTO" in w for w in Settings(_env_file=None, tunnel=True).runtime_warnings())
    assert not any("EXPUESTO" in w for w in Settings(_env_file=None).runtime_warnings())


def test_cliente_de_union_cross_plataforma(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app()) as c:
        host = c.post("/auth/host", json={"subject": "h", "session_id": "s",
                      "project_id": "demo", "bootstrap_token": "change-me-bootstrap"}).json()["token"]
        code = c.post("/share", headers={"authorization": f"Bearer {host}"}).json()["code"]
        r = c.get(f"/join/{code}/client.py")
        assert r.status_code == 200 and "text/x-python" in r.headers["content-type"]
        body = r.text
        assert code in body and "urllib.request" in body and "vibesync_mcp.py" in body
        compile(body, "client.py", "exec")                 # script válido
        assert c.get("/join/INVALIDO/client.py").status_code == 410
        # el conector autónomo se sirve y es Python válido (solo mcp+httpx)
        cn = c.get(f"/join/{code}/connector.py")
        assert cn.status_code == 200 and "FastMCP" in cn.text
        compile(cn.text, "connector.py", "exec")
        assert "import vibesync" not in cn.text          # autónomo: no arrastra el paquete
