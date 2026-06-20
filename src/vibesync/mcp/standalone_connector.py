#!/usr/bin/env python3
"""VibeSync MCP connector (autonomo). Conecta tu IDE (Antigravity / Claude Code /
Cursor) a un host VibeSync.

UNICA dependencia:  pip install mcp httpx
No requiere instalar el paquete 'vibesync'. Se corre con:  python vibesync_mcp.py

Variables de entorno (las pone la config MCP de tu IDE):
    VIBESYNC_URL                   URL del host (p. ej. la del tunel)
    VIBESYNC_PROJECT_ID            proyecto al que te conectas (p. ej. api-tucon)
    VIBESYNC_GUEST_TOKEN           token de invitado ya emitido (recomendado), o
    VIBESYNC_HOST_BOOTSTRAP_TOKEN  para auto-provisionar tu sesion
"""
import os
import sys
import uuid

try:
    import httpx
    from mcp.server.fastmcp import FastMCP
except ModuleNotFoundError:
    sys.stderr.write("Faltan dependencias. Instala con:  pip install mcp httpx\n")
    raise

URL = os.environ.get("VIBESYNC_URL", "http://localhost:8000").rstrip("/")
SESSION = os.environ.get("VIBESYNC_SESSION_ID", "antigravity")
AGENT = os.environ.get("VIBESYNC_AGENT_KIND", "antigravity")
PROJECT = os.environ.get("VIBESYNC_PROJECT_ID") or None

mcp = FastMCP("VibeSync")
_token = None


def _acquire():
    g = os.environ.get("VIBESYNC_GUEST_TOKEN")
    if g:
        return g
    boot = os.environ.get("VIBESYNC_HOST_BOOTSTRAP_TOKEN")
    if not boot:
        raise RuntimeError("Define VIBESYNC_GUEST_TOKEN o VIBESYNC_HOST_BOOTSTRAP_TOKEN.")
    with httpx.Client(base_url=URL, timeout=20) as c:
        h = c.post("/auth/host", json={"subject": "host:ide", "session_id": SESSION,
                                       "bootstrap_token": boot, "project_id": PROJECT})
        h.raise_for_status()
        ht = h.json()["token"]
        gg = c.post("/auth/guest", headers={"authorization": "Bearer " + ht},
                    json={"session_id": SESSION, "agent_kind": AGENT, "project_id": PROJECT})
        gg.raise_for_status()
        return gg.json()["token"]


def _hdr():
    global _token
    if _token is None:
        _token = _acquire()
    return {"authorization": "Bearer " + _token}


def _req(method, path, **kw):
    global _token
    with httpx.Client(base_url=URL, timeout=60) as c:
        r = c.request(method, path, headers=_hdr(), **kw)
        if r.status_code == 401:
            _token = None
            r = c.request(method, path, headers=_hdr(), **kw)
        r.raise_for_status()
        return r.json()


def _intent(kind, changes=None):
    return _req("POST", "/intents", json={"intent_id": "ide-" + uuid.uuid4().hex[:10],
                                          "kind": kind, "session_id": SESSION,
                                          "changes": changes or []})


@mcp.tool()
def vibesync_context():
    """A donde va el push y como trabajar en este proyecto (leelo al empezar)."""
    return _req("GET", "/context")


@mcp.tool()
def vibesync_sync():
    """Snapshot del Arbol de Estado vigente. Llamalo ANTES de escribir en disco."""
    return _req("GET", "/state")


@mcp.tool()
def vibesync_propose(changes):
    """Pre-vuelo: reporta conflictos SIN consolidar.

    changes = [ {"path", "op": create|update|delete, "proposed_content"?} ].
    """
    return _intent("propose", changes)


@mcp.tool()
def vibesync_commit(changes):
    """Consolida cambios. Pasa por sandbox + fusion; si toca algo sensible queda
    retenido para aprobacion humana (no se hace push sin visto bueno)."""
    return _intent("commit", changes)


@mcp.tool()
def vibesync_pending_sync():
    """Cambios remotos sostenidos por seguridad (auto-pull bloqueado)."""
    return _req("GET", "/sync/pending")


@mcp.tool()
def vibesync_task_claim(project_id=None):
    """Reclama la siguiente tarea de remote-control para trabajarla."""
    return _req("POST", "/tasks/claim-next", json={"project_id": project_id})


@mcp.tool()
def vibesync_task_progress(task_id, text="", status=None):
    """Reporta avance/estado de una tarea (se difunde al chat del admin)."""
    return _req("POST", "/tasks/" + task_id + "/progress",
                json={"text": text, "status": status})


def main():
    mcp.run()


if __name__ == "__main__":
    main()
