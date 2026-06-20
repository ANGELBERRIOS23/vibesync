"""Cliente de sincronización del IDE — AUTO-PULL seguro y token-friendly.

Es un **daemon de automatización**: escucha avisos de git por WebSocket y
actualiza la copia local. NO llama a ningún LLM ni gasta tokens en cada cambio.

Decisión por seguridad (no rompe nada en local):
  * actualización limpia (fast-forward, o cambios locales en otros archivos)
    → hace `git pull` solo y silencioso (`✓ AUTO-ACTUALIZADO`),
  * riesgo de romper (editas un archivo que también cambió arriba, o tienes
    commits locales sin publicar) → **NO toca nada**, avisa al dev y REPORTA la
    pendiente al servidor. El agente la consulta luego (tool MCP), solo cuando
    necesita decidir — así el modelo se involucra (y gasta tokens) bajo demanda.

Reconecta con backoff y refresca el token si la conexión se cae.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import websockets

from vibesync.git import mirror

URL = os.environ.get("VIBESYNC_URL", "http://localhost:8000").rstrip("/")
PROJECT_ID = os.environ.get("VIBESYNC_PROJECT_ID", "")
WORKDIR = os.environ.get("VIBESYNC_WORKDIR", ".")
TRUNK = os.environ.get("VIBESYNC_TRUNK", "main")
SESSION_ID = os.environ.get("VIBESYNC_SESSION_ID", f"ide-{PROJECT_ID or 'default'}")


def log(msg: str) -> None:
    print(msg, flush=True)


def _acquire_token() -> str:
    explicit = os.environ.get("VIBESYNC_GUEST_TOKEN")
    if explicit:
        return explicit
    bootstrap = os.environ.get("VIBESYNC_HOST_BOOTSTRAP_TOKEN")
    if not bootstrap:
        raise RuntimeError("Define VIBESYNC_GUEST_TOKEN o VIBESYNC_HOST_BOOTSTRAP_TOKEN.")
    with httpx.Client(base_url=URL, timeout=15) as c:
        host = c.post("/auth/host", json={
            "subject": "host:sync-client", "session_id": SESSION_ID,
            "project_id": PROJECT_ID, "bootstrap_token": bootstrap,
        })
        host.raise_for_status()
        guest = c.post("/auth/guest",
                       headers={"authorization": f"Bearer {host.json()['token']}"},
                       json={"session_id": SESSION_ID, "project_id": PROJECT_ID,
                             "agent_kind": "ide-sync"})
        guest.raise_for_status()
        return guest.json()["token"]


async def _report(token: str, verdict, commit: str) -> None:
    async with httpx.AsyncClient(base_url=URL, timeout=15,
                                 headers={"authorization": f"Bearer {token}"}) as c:
        await c.post("/sync/report", json={
            "kind": verdict.kind, "reason": verdict.reason, "incoming_commit": commit,
            "incoming_files": verdict.incoming_files, "local_changes": verdict.local_changes,
        })


async def _clear(token: str) -> None:
    async with httpx.AsyncClient(base_url=URL, timeout=15,
                                 headers={"authorization": f"Bearer {token}"}) as c:
        await c.post("/sync/clear")


async def _handle(msg: dict, token: str) -> None:
    if msg.get("type") == "collision_alert":
        log(f"⚠ COLISIÓN notificada al IDE: {msg.get('payload')}")
        return
    if msg.get("type") == "snapshot":
        log("· snapshot inicial recibido")
        return
    if msg.get("type") != "git_update":
        return
    p = msg.get("payload", {})
    if p.get("project_id") != PROJECT_ID:
        return
    commit = p.get("commit", "")
    log(f"← git_update v{p.get('version')} (commit {commit})")
    verdict = await asyncio.to_thread(mirror.update_verdict, WORKDIR, TRUNK)
    if verdict.kind == "up_to_date":
        return
    if verdict.safe_to_pull:
        new = await asyncio.to_thread(mirror.pull_ff, WORKDIR, TRUNK)
        log(f"✓ AUTO-ACTUALIZADO sin tocar nada → {new} ({verdict.kind})")
        await _clear(token)
    else:
        log(f"🛑 NO actualizo (podría romper): {verdict.reason}")
        log("   → reportado como pendiente; el agente decidirá cómo proceder.")
        await _report(token, verdict, commit)


async def run() -> None:
    backoff = 1
    while True:
        try:
            token = await asyncio.to_thread(_acquire_token)
            ws_url = URL.replace("http", "ws", 1) + f"/ws/agents?token={token}"
            async with websockets.connect(ws_url) as ws:
                backoff = 1
                log(f"READY · escuchando proyecto '{PROJECT_ID}' en {WORKDIR} (tronco {TRUNK})")
                async for raw in ws:
                    # Un error manejando UN evento no debe tumbar el listener.
                    try:
                        await _handle(json.loads(raw), token)
                    except Exception as exc:  # noqa: BLE001
                        log(f"✗ error manejando evento: {exc!r}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconexión resiliente
            log(f"· conexión caída ({type(exc).__name__}); reintento en {backoff}s")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


def main() -> None:
    if not PROJECT_ID:
        sys.stderr.write("Define VIBESYNC_PROJECT_ID.\n")
        sys.exit(2)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
