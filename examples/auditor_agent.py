#!/usr/bin/env python3
"""Agente AUDITOR headless (sin IDE): revisa el proyecto y publica hallazgos.

Demuestra cómo un harness autónomo (openclaw / hermes) se conecta a VibeSync solo
con HTTP + un token para auditar/revisar seguridad, en paralelo a otros agentes
que construyen. Lee estado/auditoría/historial y publica hallazgos que se
difunden al Mission Control y disparan webhooks (n8n/Slack).

Uso:
  VIBESYNC_URL=... VIBESYNC_GUEST_TOKEN=...  python examples/auditor_agent.py
  # o por share link:
  VIBESYNC_JOIN_URL=https://host/join/<code> python examples/auditor_agent.py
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
    if JOIN and not token:
        host, code = JOIN.split("/join/", 1)
        token = req("POST", f"/join/{code.strip('/')}/accept", {}, base=host)["token"]

    state = req("GET", "/state", token=token)
    audit = req("GET", "/audit", token=token)
    history = req("GET", "/history", token=token)
    print(f"Auditoría: {len(state['nodes'])} archivos · "
          f"{len(audit.get('records', []))} eventos · {len(history.get('commits', []))} commits")

    # Aquí un auditor real correría su análisis (SAST, secret-scan, etc.).
    # A modo de ejemplo, publica un hallazgo:
    finding = req("POST", "/reviews", {
        "title": "Revisión de seguridad completada por agente headless",
        "severity": "info", "kind": "security",
        "detail": "Escaneo automático ejecutado; sin secretos en texto plano detectados.",
        "paths": list(state["nodes"])[:3]}, token=token)
    print(f"Hallazgo publicado: {finding['review_id']} [{finding['severity']}] {finding['title']}")


if __name__ == "__main__":
    main()
