"""Conector MCP de VibeSync para IDEs (Claude Code, Cursor, …).

Es un servidor MCP **stdio** que el IDE lanza como subproceso y que actúa como
un *proxy delgado* hacia el backend de VibeSync (vía su API REST). Toda la
lógica (clasificación, enrutado de LLM, sandbox, resolución) vive en el
servidor: el conector solo expone herramientas y reenvía. Por eso, **al
actualizar el servidor VibeSync, todos los IDEs quedan al día sin reinstalar
nada**.

Instalación / "siempre actualizado":
    # opción A — el IDE lo lanza con uvx, siempre la última versión publicada:
    uvx --from "vibesync[mcp]" vibesync-mcp
    # opción B — instalado localmente:
    pip install "vibesync[mcp]" && vibesync-mcp

Configuración (variables de entorno que pasa el IDE):
    VIBESYNC_URL                base del backend (p. ej. https://vibesync.tu-dominio)
    VIBESYNC_GUEST_TOKEN        JWT de invitado ya emitido  (recomendado), o bien
    VIBESYNC_HOST_BOOTSTRAP_TOKEN + VIBESYNC_SESSION_ID + VIBESYNC_AGENT_KIND
                               para que el conector se auto-provisione un invitado.
"""
from __future__ import annotations

import os
import sys

try:
    import httpx
    from mcp.server.fastmcp import FastMCP
except ModuleNotFoundError:  # pragma: no cover - guía clara si falta el extra
    sys.stderr.write(
        "VibeSync MCP: faltan dependencias. Instala con:\n"
        "    pip install mcp httpx\n"
    )
    raise

VIBESYNC_URL = os.environ.get("VIBESYNC_URL", "http://localhost:8000").rstrip("/")
SESSION_ID = os.environ.get("VIBESYNC_SESSION_ID", "ide-session")
AGENT_KIND = os.environ.get("VIBESYNC_AGENT_KIND", "claude-code")
# Proyecto al que se ata esta conexión (multi-repo). Sin él, cae a "_default".
PROJECT_ID = os.environ.get("VIBESYNC_PROJECT_ID") or None
# El agente CENTRAL/admin pone VIBESYNC_AS_HOST=true para usar las herramientas
# de administración (notificar, gestionar destinatarios). Un IDE normal lo deja
# en false y opera como invitado.
AS_HOST = os.environ.get("VIBESYNC_AS_HOST", "").lower() in ("1", "true", "yes")

mcp = FastMCP("VibeSync")
_token: str | None = None


def _acquire_token() -> str:
    """Devuelve el JWT de invitado (explícito) o lo auto-provisiona vía Host."""
    explicit = os.environ.get("VIBESYNC_GUEST_TOKEN")
    if explicit:
        return explicit
    bootstrap = os.environ.get("VIBESYNC_HOST_BOOTSTRAP_TOKEN")
    if not bootstrap:
        raise RuntimeError(
            "Configura VIBESYNC_GUEST_TOKEN, o VIBESYNC_HOST_BOOTSTRAP_TOKEN para "
            "auto-provisionar un invitado."
        )
    with httpx.Client(base_url=VIBESYNC_URL, timeout=15) as c:
        host = c.post("/auth/host", json={
            "subject": os.environ.get("VIBESYNC_SUBJECT", "host:ide"),
            "session_id": SESSION_ID,
            "bootstrap_token": bootstrap,
            "project_id": PROJECT_ID,
        })
        host.raise_for_status()
        host_token = host.json()["token"]
        if AS_HOST:  # agente central/admin: conserva el rol host para administrar
            return host_token
        guest = c.post("/auth/guest", headers={"authorization": f"Bearer {host_token}"},
                       json={"session_id": SESSION_ID, "agent_kind": AGENT_KIND,
                             "project_id": PROJECT_ID})
        guest.raise_for_status()
        return guest.json()["token"]


def _headers() -> dict:
    global _token
    if _token is None:
        _token = _acquire_token()
    return {"authorization": f"Bearer {_token}"}


def _request(method: str, path: str, **kw) -> dict:
    with httpx.Client(base_url=VIBESYNC_URL, timeout=60) as c:
        resp = c.request(method, path, headers=_headers(), **kw)
        if resp.status_code == 401:  # token expirado → re-provisiona una vez
            global _token
            _token = None
            resp = c.request(method, path, headers=_headers(), **kw)
        resp.raise_for_status()
        return resp.json()


def _intent(kind: str, changes: list[dict] | None = None, intent_id: str | None = None) -> dict:
    import uuid

    return _request("POST", "/intents", json={
        "intent_id": intent_id or f"ide-{uuid.uuid4().hex[:10]}",
        "kind": kind,
        "session_id": SESSION_ID,
        "changes": changes or [],
    })


# ── Herramientas MCP expuestas al IDE ───────────────────────────────────────
@mcp.tool()
def vibesync_status() -> dict:
    """Estado del servidor VibeSync y versión actual del árbol de estado."""
    return _request("GET", "/health")


@mcp.tool()
def vibesync_sync() -> dict:
    """Devuelve el snapshot del Árbol de Estado vigente.

    Llama a esto ANTES de escribir en disco para planificar contra estado fresco.
    """
    return _request("GET", "/state")


@mcp.tool()
def vibesync_reserve(paths: list[str]) -> dict:
    """Reserva (bloquea) rutas para edición exclusiva optimista."""
    return _intent("reserve", [{"path": p, "op": "update"} for p in paths])


@mcp.tool()
def vibesync_propose(changes: list[dict]) -> dict:
    """Propone cambios y obtiene reporte de conflicto + resolución (pre-vuelo).

    `changes`: lista de objetos { "path", "op": create|update|delete|rename,
    "proposed_content"?, "base_hash"?, "rename_to"? }. NO consolida en el árbol;
    úsalo para saber si es seguro escribir en disco.
    """
    return _intent("propose", changes)


@mcp.tool()
def vibesync_commit(changes: list[dict]) -> dict:
    """Consolida cambios libres de conflicto en el árbol y (si hay Git) hace push."""
    return _intent("commit", changes)


@mcp.tool()
def vibesync_release(paths: list[str]) -> dict:
    """Libera rutas previamente reservadas."""
    return _intent("release", [{"path": p, "op": "update"} for p in paths])


@mcp.tool()
def vibesync_audit() -> dict:
    """Auditoría reciente de la sesión (quién editó qué y con qué resultado)."""
    return _request("GET", "/audit")


@mcp.tool()
def vibesync_pending_sync() -> dict:
    """Actualizaciones de Git SOSTENIDAS por seguridad (auto-pull bloqueado).

    Llama a esto cuando quieras saber si hay cambios remotos que NO se aplicaron
    para no romper la copia local (p. ej. editas un archivo que también cambió
    arriba). Devuelve el motivo y los archivos en conflicto para decidir cómo
    proceder (confirmar/guardar cambios y luego actualizar). Consulta bajo
    demanda: el auto-pull seguro corre como automatización, sin gastar tokens.
    """
    return _request("GET", "/sync/pending")


@mcp.tool()
def vibesync_memory_search(tag: str | None = None, limit: int = 20) -> dict:
    """Memoria de equipo: decisiones y convenciones compartidas del proyecto.

    Léela ANTES de tareas no triviales para heredar el contexto del equipo
    (por qué se hizo algo, convenciones, gotchas). Filtra por `tag` si quieres.
    """
    q = f"/memory?limit={limit}" + (f"&tag={tag}" if tag else "")
    return _request("GET", q)


@mcp.tool()
def vibesync_memory_add(text: str, tags: list[str] | None = None) -> dict:
    """Guarda una nota en la memoria de equipo (decisión/convención/gotcha)."""
    return _request("POST", "/memory", json={"text": text, "tags": tags or []})


@mcp.tool()
def vibesync_history(limit: int = 30) -> dict:
    """Historial de commits del proyecto (versión, autor, archivos) — agent-blame."""
    return _request("GET", f"/history?limit={limit}")


@mcp.tool()
def vibesync_undo() -> dict:
    """Deshace el último commit del proyecto (genera un commit de reversión)."""
    return _request("POST", "/history/undo")


@mcp.tool()
def vibesync_revert(to_version: int) -> dict:
    """Revierte el proyecto al estado de una versión previa (time-travel)."""
    return _request("POST", "/history/revert", json={"to_version": to_version})


@mcp.tool()
def vibesync_share(ttl_hours: int = 24, max_uses: int = 20) -> dict:
    """Genera un LINK para invitar a alguien a colaborar en este proyecto.

    Devuelve `join_url` (para pasarle a la otra persona): al abrirlo, su IDE
    descarga el proyecto y queda listo para mandar cambios — sin que configure
    nada. Pásale el `join_url` y a trabajar.
    """
    return _request("POST", f"/share?ttl_hours={ttl_hours}&max_uses={max_uses}")


@mcp.tool()
def vibesync_context() -> dict:
    """Contexto del proyecto: a DÓNDE van tus cambios (push), modo y si hay IA.

    Llama a esto al empezar: te dice si el push lo hace la nube central o el host,
    a qué remoto, el tronco y cómo debes trabajar (coordinar por VibeSync, no
    hacer git push directo).
    """
    return _request("GET", "/context")


@mcp.tool()
def vibesync_context_graph(paths: list[str] | None = None) -> dict:
    """Memoria/grafo del proyecto: contexto COMPACTO (símbolos/notas/commits).

    Úsalo en vez de leer archivos completos: ahorra tokens y te da continuidad.
    Pasa `paths` para enfocar el contexto; sin `paths` devuelve el grafo entero.
    """
    if paths:
        return _request("GET", "/graph/context?paths=" + ",".join(paths))
    return _request("GET", "/graph")


@mcp.tool()
def vibesync_review(title: str, severity: str = "medium", kind: str = "security",
                    detail: str = "", paths: list[str] | None = None) -> dict:
    """Publica un hallazgo (auditoría/seguridad/revisión) en el proyecto.

    Para agentes que revisan/auditan: el hallazgo se difunde al Mission Control y
    dispara webhooks (n8n/Slack). `severity`: info|low|medium|high|critical.
    """
    return _request("POST", "/reviews", json={"title": title, "severity": severity,
                                              "kind": kind, "detail": detail, "paths": paths or []})


@mcp.tool()
def vibesync_reviews(limit: int = 50) -> dict:
    """Lista los hallazgos/revisiones del proyecto."""
    return _request("GET", f"/reviews?limit={limit}")


@mcp.tool()
def vibesync_notify(text: str = "✅ Prueba de VibeSync.", project_id: str | None = None) -> dict:
    """Envía un mensaje del agente central a los destinatarios (Telegram/WhatsApp).

    Requiere rol host (configura VIBESYNC_AS_HOST=true en el agente central). Con
    el texto por defecto sirve como prueba de que los canales funcionan.
    """
    return _request("POST", "/integrations/notify", json={"text": text, "project_id": project_id})


@mcp.tool()
def vibesync_recipients() -> dict:
    """Lista los destinatarios de notificaciones y el estado de cada canal (host)."""
    return _request("GET", "/integrations/recipients")


@mcp.tool()
def vibesync_recipient_add(channel: str, address: str, role: str = "watcher",
                           label: str = "", project_id: str | None = None) -> dict:
    """Agrega un destinatario (host-only). `channel`: telegram|whatsapp|webhook.

    `role`: admin (recibe Y puede comandar al agente) | watcher (solo recibe).
    `address`: chat_id (Telegram) | teléfono E.164 (WhatsApp) | URL (webhook).
    """
    return _request("POST", "/integrations/recipients", json={
        "channel": channel, "address": address, "role": role,
        "label": label, "project_id": project_id})


# ── Remote-control: aprobaciones + tareas dirigibles ───────────────────────
@mcp.tool()
def vibesync_approvals(status: str = "pending") -> dict:
    """Lista los commits retenidos a la espera de visto bueno humano (HITL)."""
    return _request("GET", f"/approvals?status={status}")


@mcp.tool()
def vibesync_approve(approval_id: str) -> dict:
    """Aprueba un commit retenido → se consolida y se hace push (requiere host)."""
    return _request("POST", f"/approvals/{approval_id}/decide", json={"approved": True})


@mcp.tool()
def vibesync_reject(approval_id: str) -> dict:
    """Rechaza un commit retenido → se descartan los cambios (requiere host)."""
    return _request("POST", f"/approvals/{approval_id}/decide", json={"approved": False})


@mcp.tool()
def vibesync_task_create(instruction: str, title: str = "", project_id: str | None = None) -> dict:
    """Crea una tarea dirigible (remote-control). Un worker la reclamará (requiere host)."""
    return _request("POST", "/tasks", json={"instruction": instruction, "title": title,
                                            "project_id": project_id})


@mcp.tool()
def vibesync_tasks(project_id: str | None = None, status: str | None = None) -> dict:
    """Lista las tareas (filtra por proyecto/estado)."""
    q = "/tasks"
    params = [p for p in (f"project_id={project_id}" if project_id else "",
                          f"status={status}" if status else "") if p]
    return _request("GET", q + ("?" + "&".join(params) if params else ""))


@mcp.tool()
def vibesync_task_claim(project_id: str | None = None) -> dict:
    """WORKER: reclama la siguiente tarea en cola para trabajarla."""
    return _request("POST", "/tasks/claim-next", json={"project_id": project_id})


@mcp.tool()
def vibesync_task_progress(task_id: str, text: str = "", status: str | None = None,
                           result: str = "") -> dict:
    """WORKER: reporta avance/estado de una tarea (se difunde al chat del admin).

    `status`: working | awaiting_approval | done | failed. Para entregar cambios,
    usa `vibesync_commit` (pasará por el gate de aprobación si toca algo sensible).
    """
    return _request("POST", f"/tasks/{task_id}/progress",
                    json={"text": text, "status": status, "result": result})


def main() -> None:
    """Entry point del script ``vibesync-mcp`` (transporte stdio)."""
    mcp.run()


if __name__ == "__main__":
    main()
