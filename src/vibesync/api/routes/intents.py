"""Vía REST para Intents (alternativa al WebSocket), snapshot y auditoría."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from vibesync.api.deps import get_audit, get_principal, get_processor
from vibesync.mcp.server import IntentProcessor, IntentResult
from vibesync.models.schemas import Intent, Principal
from vibesync.security.audit import AuditLog

router = APIRouter(tags=["intents"])


@router.get("/state")
async def read_state(request: Request, principal: Principal = Depends(get_principal)):
    """Snapshot del Árbol de Estado del PROYECTO del agente (multi-repo)."""
    tree = request.app.state.state_store.get(principal.project_id)
    snapshot = await tree.snapshot()
    return {
        "project_id": principal.project_id,
        "root_version": snapshot.root_version,
        "issued_at": snapshot.issued_at,
        "nodes": snapshot.nodes,
    }


@router.get("/pull")
def pull_state(request: Request, principal: Principal = Depends(get_principal)):
    """Contenido consolidado más reciente ``{ruta: contenido}`` del proyecto.

    Lo usa el daemon de sync EN VIVO al conectarse, para traer lo que ya existe
    (no solo los cambios futuros). El contenido sale del historial de commits.
    """
    pid = principal.project_id or "_default"
    history = request.app.state.history
    version = history.latest_version(pid)
    files = history.state_at(pid, version) if version else {}
    files = {p: c for p, c in files.items() if c is not None}   # excluye borrados
    return {"project_id": pid, "version": version, "files": files}


@router.post("/intents", response_model=IntentResult)
async def submit_intent(
    intent: Intent,
    principal: Principal = Depends(get_principal),
    processor: IntentProcessor = Depends(get_processor),
):
    # La identidad la fija el token, no el cuerpo (Zero-Trust).
    intent.session_id = principal.session_id
    return await processor.process(intent, principal)


@router.get("/audit")
def read_audit(
    limit: int = 100,
    principal: Principal = Depends(get_principal),
    audit: AuditLog = Depends(get_audit),
):
    # Un Host ve toda la sesión; un invitado solo su propia sesión.
    records = audit.recent(session_id=principal.session_id, limit=limit)
    return {"session_id": principal.session_id, "records": [r.__dict__ for r in records]}
