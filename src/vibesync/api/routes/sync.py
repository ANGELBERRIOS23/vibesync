"""Endpoints de sincronización pendiente (escalado token-friendly).

El daemon del IDE reporta aquí cuando SOSTIENE un auto-pull por seguridad. El
agente consulta `GET /sync/pending` **solo cuando lo necesita** → no se gastan
tokens en cada cambio de git, únicamente cuando hay una decisión que tomar.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal
from vibesync.sync.pending import PendingUpdate

router = APIRouter(prefix="/sync", tags=["sync"])


class SyncReport(BaseModel):
    kind: str                       # conflict_risk | diverged
    reason: str
    incoming_commit: str = ""
    incoming_files: list[str] = []
    local_changes: list[str] = []


@router.post("/report")
def report(body: SyncReport, request: Request, principal: Principal = Depends(get_principal)):
    if not principal.project_id:
        raise HTTPException(status_code=400, detail="El token no trae project_id.")
    request.app.state.pending.report(PendingUpdate(
        project_id=principal.project_id, reported_by=principal.subject,
        kind=body.kind, reason=body.reason, incoming_commit=body.incoming_commit,
        incoming_files=body.incoming_files, local_changes=body.local_changes, at=time.time(),
    ))
    return {"ok": True}


@router.get("/pending")
def pending(request: Request, principal: Principal = Depends(get_principal)):
    """Lo consulta el agente (vía MCP) para decidir cómo proceder con una colisión."""
    if not principal.project_id:
        return {"pending": []}
    items = request.app.state.pending.list(principal.project_id)
    return {"project_id": principal.project_id, "pending": [u.to_dict() for u in items]}


@router.post("/clear")
def clear(request: Request, principal: Principal = Depends(get_principal)):
    if principal.project_id:
        request.app.state.pending.clear(principal.project_id, principal.subject)
    return {"ok": True}
