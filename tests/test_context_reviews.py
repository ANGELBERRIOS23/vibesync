"""Pruebas de /context (a dónde va el push) y /reviews (hallazgos de agentes)."""
from fastapi.testclient import TestClient

from vibesync.main import create_app


def test_context_y_reviews(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app()) as c:
        host = c.post("/auth/host", json={"subject": "h", "session_id": "s",
                      "project_id": "demo", "bootstrap_token": "change-me-bootstrap"}).json()["token"]
        H = {"authorization": f"Bearer {host}"}

        ctx = c.get("/context", headers=H).json()
        assert ctx["project_id"] == "demo"
        assert ctx["push_mode"] in ("cloud", "host")
        assert "how_to_work" in ctx and "ai_enabled" in ctx

        rv = c.post("/reviews", headers=H,
                    json={"title": "posible secreto", "severity": "high", "kind": "security"}).json()
        assert rv["severity"] == "high" and rv["review_id"]
        lst = c.get("/reviews", headers=H).json()
        assert any(r["title"] == "posible secreto" for r in lst["reviews"])
