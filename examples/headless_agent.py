#!/usr/bin/env python3
"""Agente AUTÓNOMO headless (sin IDE) que colabora en un proyecto VibeSync.

Pensado para harnesses tipo openclaw / hermes: solo necesita HTTP + un token.
Demuestra el ciclo: conocer el contexto (a dónde va el push) → leer estado →
proponer/consolidar cambios. Varios de estos pueden trabajar en paralelo sobre
el mismo proyecto, coordinados por VibeSync.

Uso:
  VIBESYNC_URL=http://host:8000 VIBESYNC_GUEST_TOKEN=... VIBESYNC_PROJECT_ID=demo \\
    python examples/headless_agent.py
  # o uniéndose por un share link (igual que la extensión, pero headless):
  VIBESYNC_JOIN_URL=https://host/join/<code> python examples/headless_agent.py
"""
import json
import os
import urllib.request

URL = os.environ.get("VIBESYNC_URL", "http://localhost:8000").rstrip("/")
TOKEN = os.environ.get("VIBESYNC_GUEST_TOKEN", "")
JOIN = os.environ.get("VIBESYNC_JOIN_URL", "")


def req(method, path, body=None, token="", base=None):
    base = base or URL
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = "Bearer " + token
    r = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(r) as resp:
        return json.loads(resp.read() or "{}")


def main():
    token = TOKEN
    if JOIN and not token:                              # canjea el share link (headless)
        host, code = JOIN.split("/join/", 1)
        acc = req("POST", f"/join/{code.strip('/')}/accept", {}, base=host)
        token = acc["token"]
        print("Unido vía link → proyecto", acc["project_id"], "| push:", acc.get("push_mode"))

    ctx = req("GET", "/context", token=token)
    print("Contexto:", ctx["how_to_work"])

    state = req("GET", "/state", token=token)
    print(f"Estado vigente: v{state['root_version']} · archivos: {list(state['nodes'])}")

    res = req("POST", "/intents", {
        "intent_id": "headless-1", "kind": "commit", "session_id": "headless",
        "changes": [{"path": "bot/notes.md", "op": "create",
                     "proposed_content": "# notas del agente headless\n"}]}, token=token)
    print(f"Commit → {res['status']} (v{res['root_version']}) en {res.get('project_id')}")


if __name__ == "__main__":
    main()
