"""Memoria de equipo: notas compartidas (decisiones, convenciones) por proyecto."""
from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(prefix="/memory", tags=["memory"])


class NoteIn(BaseModel):
    text: str
    tags: list[str] = []


@router.post("")
def add_note(body: NoteIn, request: Request, principal: Principal = Depends(get_principal)):
    note = request.app.state.memory.add(
        project_id=principal.project_id or "_default",
        author=principal.subject, text=body.text, tags=body.tags,
    )
    return asdict(note)


@router.get("")
def list_notes(request: Request, principal: Principal = Depends(get_principal),
               limit: int = 50, tag: str | None = None):
    pid = principal.project_id or "_default"
    notes = request.app.state.memory.list(pid, limit=limit, tag=tag)
    return {"project_id": pid, "notes": [asdict(n) for n in notes]}
