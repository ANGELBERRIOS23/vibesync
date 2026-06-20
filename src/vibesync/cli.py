"""CLI de VibeSync — clásico, para host y para el núcleo central.

  vibesync serve | host | sync | mcp        ← arrancar componentes
  vibesync login --url URL (--token T | --bootstrap B [--project P])
  vibesync status | projects | context | history | undo | reviews | share

Guarda la sesión en ~/.vibesync/config.json para que los comandos cliente la
usen (login fácil). Usa solo la stdlib (urllib) — sin dependencias.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

CFG = Path.home() / ".vibesync" / "config.json"


def _load() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save(cfg: dict) -> None:
    CFG.parent.mkdir(parents=True, exist_ok=True)
    CFG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _http(method: str, url: str, body=None, token: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read() or "{}")
    except urllib.error.HTTPError as e:
        return {"error": e.code, "detail": e.read().decode(errors="ignore")[:300]}
    except urllib.error.URLError as e:
        return {"error": "conexión", "detail": str(e.reason)}


def _api(method: str, path: str, body=None) -> dict:
    cfg = _load()
    if not cfg.get("url"):
        return {"error": "sin sesión — corre primero: vibesync login --url ... --bootstrap ..."}
    return _http(method, cfg["url"].rstrip("/") + path, body, cfg.get("token"))


def _show(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_login(a) -> int:
    token = a.token
    if not token and a.bootstrap:
        r = _http("POST", a.url.rstrip("/") + "/auth/host", {
            "subject": "cli", "session_id": "cli", "project_id": a.project,
            "bootstrap_token": a.bootstrap})
        token = r.get("token")
        if not token:
            _show(r); return 1
    if not token:
        print("Da --token o --bootstrap.", file=sys.stderr); return 2
    _save({"url": a.url.rstrip("/"), "token": token, "project_id": a.project})
    print(f"✓ sesión guardada en {CFG} (proyecto: {a.project or '—'})")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="vibesync", description="VibeSync — orquestador de agentes de IA")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="arranca el núcleo central (uvicorn)")
    sub.add_parser("host", help="modo host-IDE (tu máquina es el cerebro)")
    sub.add_parser("sync", help="daemon de auto-sync (auto-pull seguro)")
    sub.add_parser("mcp", help="servidor MCP stdio para IDEs")
    lp = sub.add_parser("login", help="guarda URL + token")
    lp.add_argument("--url", required=True)
    lp.add_argument("--token"); lp.add_argument("--bootstrap"); lp.add_argument("--project", default="")
    for name in ("status", "projects", "context", "history", "reviews"):
        sub.add_parser(name)
    sub.add_parser("undo", help="deshace el último commit")
    shp = sub.add_parser("share", help="genera un link de invitación")
    shp.add_argument("--ttl", type=int, default=24)
    rp = sub.add_parser("review", help="publica un hallazgo")
    rp.add_argument("title"); rp.add_argument("--severity", default="medium")
    rp.add_argument("--kind", default="security")
    np = sub.add_parser("notify", help="manda un mensaje a los destinatarios (host)")
    np.add_argument("text", nargs="?", default="✅ Prueba de VibeSync.")
    np.add_argument("--project", default=None)
    sub.add_parser("recipients", help="lista destinatarios y estado de canales (host)")
    rap = sub.add_parser("recipient-add", help="agrega un destinatario (host)")
    rap.add_argument("channel", choices=("telegram", "whatsapp", "webhook"))
    rap.add_argument("address", help="chat_id | teléfono E.164 | URL del webhook")
    rap.add_argument("--role", default="watcher", choices=("admin", "watcher"))
    rap.add_argument("--label", default=""); rap.add_argument("--project", default=None)
    # Remote-control: tareas dirigibles + aprobaciones (HITL).
    ap = sub.add_parser("ask", help="crea una tarea para el agente (remote-control)")
    ap.add_argument("instruction"); ap.add_argument("--project", default=None)
    tp = sub.add_parser("tasks", help="lista tareas"); tp.add_argument("--project", default=None)
    tp.add_argument("--status", default=None)
    tgp = sub.add_parser("task", help="detalle de una tarea"); tgp.add_argument("task_id")
    cnp = sub.add_parser("claim", help="WORKER: reclama la siguiente tarea")
    cnp.add_argument("--project", default=None)
    sub.add_parser("approvals", help="lista commits pendientes de aprobar")
    apv = sub.add_parser("approve", help="aprueba un commit retenido"); apv.add_argument("id")
    rjp = sub.add_parser("reject", help="rechaza un commit retenido"); rjp.add_argument("id")
    sub.add_parser("standup", help="manda un resumen a los destinatarios (host)")
    mpp = sub.add_parser("model-policy", help="fija política de modelo de un proyecto (host)")
    mpp.add_argument("project_id"); mpp.add_argument("--tier-floor", type=int, default=0)
    mpp.add_argument("--provider", default="")
    a = p.parse_args()

    if a.cmd == "serve":
        from vibesync.main import run; run()
    elif a.cmd == "host":
        from vibesync.host import main as m; m()
    elif a.cmd == "sync":
        from vibesync.sync_client import main as m; m()
    elif a.cmd == "mcp":
        from vibesync.mcp.connector import main as m; m()
    elif a.cmd == "login":
        sys.exit(cmd_login(a))
    elif a.cmd == "status":
        _show(_api("GET", "/health")); _show(_api("GET", "/metrics"))
    elif a.cmd == "projects":
        _show(_api("GET", "/projects"))
    elif a.cmd == "context":
        _show(_api("GET", "/context"))
    elif a.cmd == "history":
        _show(_api("GET", "/history"))
    elif a.cmd == "undo":
        _show(_api("POST", "/history/undo"))
    elif a.cmd == "reviews":
        _show(_api("GET", "/reviews"))
    elif a.cmd == "share":
        _show(_api("POST", f"/share?ttl_hours={a.ttl}"))
    elif a.cmd == "review":
        _show(_api("POST", "/reviews", {"title": a.title, "severity": a.severity, "kind": a.kind}))
    elif a.cmd == "notify":
        _show(_api("POST", "/integrations/notify", {"text": a.text, "project_id": a.project}))
    elif a.cmd == "recipients":
        _show(_api("GET", "/integrations/recipients"))
    elif a.cmd == "recipient-add":
        _show(_api("POST", "/integrations/recipients", {"channel": a.channel, "address": a.address,
              "role": a.role, "label": a.label, "project_id": a.project}))
    elif a.cmd == "ask":
        _show(_api("POST", "/tasks", {"instruction": a.instruction, "project_id": a.project}))
    elif a.cmd == "tasks":
        q = "/tasks" + ("?project_id=" + a.project if a.project else "")
        _show(_api("GET", q))
    elif a.cmd == "task":
        _show(_api("GET", f"/tasks/{a.task_id}"))
    elif a.cmd == "claim":
        _show(_api("POST", "/tasks/claim-next", {"project_id": a.project}))
    elif a.cmd == "approvals":
        _show(_api("GET", "/approvals"))
    elif a.cmd == "approve":
        _show(_api("POST", f"/approvals/{a.id}/decide", {"approved": True}))
    elif a.cmd == "reject":
        _show(_api("POST", f"/approvals/{a.id}/decide", {"approved": False}))
    elif a.cmd == "standup":
        _show(_api("POST", "/integrations/standup"))
    elif a.cmd == "model-policy":
        _show(_api("POST", f"/projects/{a.project_id}/model-policy",
              {"tier_floor": a.tier_floor, "provider": a.provider}))
    else:
        p.print_help()


if __name__ == "__main__":
    main()
