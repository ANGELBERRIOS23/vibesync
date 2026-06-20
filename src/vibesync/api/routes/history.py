"""Time-travel: historial, undo y revert (append-only, estilo `git revert`)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Intent, IntentKind, Principal

router = APIRouter(prefix="/history", tags=["history"])


class RevertIn(BaseModel):
    to_version: int


@router.get("")
def list_history(request: Request, limit: int = 50, principal: Principal = Depends(get_principal)):
    pid = principal.project_id or "_default"
    return {"project_id": pid, "commits": request.app.state.history.list(pid, limit=limit)}


async def _apply_revert(request: Request, principal: Principal, to_version: int) -> dict:
    pid = principal.project_id or "_default"
    changes = request.app.state.history.revert_changeset(pid, to_version)
    if not changes:
        return {"status": "noop", "detail": f"el estado ya coincide con v{to_version}"}
    intent = Intent(
        intent_id=f"revert-{uuid.uuid4().hex[:8]}", kind=IntentKind.COMMIT,
        session_id=principal.session_id, changes=changes,
        rationale=f"revert a v{to_version}")
    result = await request.app.state.processor.process(intent, principal)
    return result.model_dump(mode="json")


@router.post("/revert")
async def revert(body: RevertIn, request: Request, principal: Principal = Depends(get_principal)):
    """Lleva el proyecto al estado de una versión previa (commit de reversión)."""
    return await _apply_revert(request, principal, body.to_version)


@router.post("/undo")
async def undo(request: Request, principal: Principal = Depends(get_principal)):
    """Deshace el último commit del proyecto."""
    pid = principal.project_id or "_default"
    latest = request.app.state.history.latest_version(pid)
    if latest <= 0:
        raise HTTPException(status_code=400, detail="No hay commits que deshacer.")
    return await _apply_revert(request, principal, latest - 1)
