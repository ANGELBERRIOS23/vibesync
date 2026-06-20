#!/usr/bin/env python3
"""Worker de remote-control — plantilla para acoplar CUALQUIER harness.

Reclama tareas que el admin crea desde el chat/CLI, las ejecuta con TU harness
(Claude Code, Codex, un agente de Antigravity, openclaw/hermes, o tu script) y
reporta avance. Sin IDE: esto corre headless en tu máquina o un runner de CI.

La "ejecución" real (la función `run_harness`) es el único punto que adaptas: ahí
invocas tu agente. Todo lo demás (cola, avance, push con aprobación) ya lo da
VibeSync. Solo stdlib (urllib) — sin dependencias.

Uso:
    export VIBESYNC_URL=https://vibesync.tu-dominio
    export VIBESYNC_GUEST_TOKEN=...      # o VIBESYNC_HOST_BOOTSTRAP_TOKEN
    export VIBESYNC_PROJECT_ID=repo-frontend
    python examples/worker_agent.py
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

URL = os.environ.get("VIBESYNC_URL", "http://localhost:8000").rstrip("/")
PROJECT = os.environ.get("VIBESYNC_PROJECT_ID") or None
POLL_SECONDS = float(os.environ.get("VIBESYNC_POLL_SECONDS", "5"))


def _token() -> str:
    tok = os.environ.get("VIBESYNC_GUEST_TOKEN")
    if tok:
        return tok
    boot = os.environ.get("VIBESYNC_HOST_BOOTSTRAP_TOKEN")
    if not boot:
        raise SystemExit("Define VIBESYNC_GUEST_TOKEN o VIBESYNC_HOST_BOOTSTRAP_TOKEN.")
    host = _http("POST", "/auth/host", {"subject": "worker", "session_id": "worker",
                                        "bootstrap_token": boot})["token"]
    return _http("POST", "/auth/guest", {"session_id": "worker", "agent_kind": "worker"},
                 token=host)["token"]


def _http(method: str, path: str, body=None, token: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = "Bearer " + token
    req = urllib.request.Request(URL + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read() or "{}")


def run_harness(instruction: str, thread: list[dict]) -> dict:
    """👉 ADÁPTAME: aquí corres tu agente real.

    Ejemplos de acople (cualquiera vale, todos hablan con VibeSync por HTTP/MCP):
      * Claude Code headless:  subprocess.run(["claude","-p", instruction, ...])
      * Codex CLI:             subprocess.run(["codex","exec", instruction])
      * Antigravity:           lanza una tarea en su Agent Manager
      * openclaw/hermes:       tu loop autónomo

    Devuelve {"summary": str, "files": {ruta: contenido}} con los cambios a
    consolidar (o files={} si solo informas). VibeSync los pasará por el sandbox,
    fusión 3-way y el gate de aprobación (rutas protegidas / secretos).
    """
    # Demo inofensiva: deja una nota; reemplázala por tu harness.
    return {"summary": f"(demo) recibí: {instruction[:80]}", "files": {}}


def main() -> None:
    token = _token()
    print(f"[worker] conectado a {URL} · proyecto={PROJECT or '(cualquiera)'}")
    while True:
        try:
            claimed = _http("POST", "/tasks/claim-next", {"project_id": PROJECT}, token=token)
            task = claimed.get("task")
            if not task:
                time.sleep(POLL_SECONDS)
                continue
            tid = task["task_id"]
            print(f"[worker] tarea {tid}: {task['title']}")
            _http("POST", f"/tasks/{tid}/progress", {"text": "🛠️ trabajando…"}, token=token)
            result = run_harness(task["instruction"], task.get("thread", []))

            # Entrega cambios (si los hay) — pasarán por aprobación si tocan algo sensible.
            if result.get("files"):
                changes = [{"path": p, "op": "update", "proposed_content": c}
                           for p, c in result["files"].items()]
                commit = _http("POST", "/intents", {
                    "intent_id": f"task-{tid}", "kind": "commit", "session_id": "worker",
                    "changes": changes}, token=token)
                status = commit.get("status")
                if status == "awaiting_approval":
                    _http("POST", f"/tasks/{tid}/progress", {
                        "text": "⏸️ cambios listos — esperando tu aprobación",
                        "status": "awaiting_approval"}, token=token)
                    continue
            _http("POST", f"/tasks/{tid}/progress", {
                "text": f"✅ {result['summary']}", "status": "done",
                "result": result["summary"]}, token=token)
        except urllib.error.URLError as exc:
            print(f"[worker] sin conexión: {exc}; reintento…")
            time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            print("\n[worker] adiós.")
            return


if __name__ == "__main__":
    main()
