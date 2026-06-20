"""Remote-control HTTP: aprobaciones (HITL) y tareas dirigibles + protocolo worker.

* Aprobaciones: el admin lista y resuelve commits retenidos (también desde el chat).
* Tareas: el admin crea/dirige; un **worker** (cualquier harness con token) reclama
  la siguiente, reporta avance y la cierra. La ejecución vive en el worker; aquí
  solo se coordina.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.events.schemas import EventType
from vibesync.models.schemas import Principal

router = APIRouter(tags=["remote-control"])


def _require_host(principal: Principal) -> None:
    if principal.role != "host":
        raise HTTPException(status_code=403, detail="Solo el admin/host puede esta acción.")


# ── Aprobaciones (Human-in-the-Loop) ──────────────────────────────────────────
@router.get("/approvals")
def list_approvals(request: Request, status: str = "pending", project_id: str | None = None,
                   principal: Principal = Depends(get_principal)):
    items = request.app.state.approvals.list(project_id=project_id, status=status or None)
    return {"approvals": [a.to_dict() for a in items]}


class DecideIn(BaseModel):
    approved: bool


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(approval_id: str, body: DecideIn, request: Request,
                          principal: Principal = Depends(get_principal)):
    _require_host(principal)
    res = await request.app.state.processor.resolve_approval(
        approval_id, approved=body.approved, principal=principal)
    if res.get("error"):
        raise HTTPException(status_code=404, detail=res["error"])
    return res


# ── Tareas (remote-control) ───────────────────────────────────────────────────
class TaskIn(BaseModel):
    instruction: str
    title: str = ""
    project_id: str | None = None


@router.post("/tasks")
def create_task(body: TaskIn, request: Request, principal: Principal = Depends(get_principal)):
    _require_host(principal)
    pid = body.project_id or principal.project_id or "_default"
    t = request.app.state.tasks.create(
        project_id=pid, title=body.title or body.instruction, instruction=body.instruction,
        created_by=principal.subject)
    return t.to_dict()


@router.get("/tasks")
def list_tasks(request: Request, project_id: str | None = None, status: str | None = None,
               principal: Principal = Depends(get_principal)):
    pid = project_id or principal.project_id
    items = request.app.state.tasks.list(project_id=pid, status=status)
    return {"tasks": [t.to_dict() for t in items]}


@router.get("/tasks/{task_id}")
def get_task(task_id: str, request: Request, principal: Principal = Depends(get_principal)):
    t = request.app.state.tasks.get(task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    return t.to_dict()


class MessageIn(BaseModel):
    text: str


@router.post("/tasks/{task_id}/messages")
async def steer_task(task_id: str, body: MessageIn, request: Request,
                     principal: Principal = Depends(get_principal)):
    _require_host(principal)
    t = request.app.state.tasks.get(task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    t.add_message("admin", body.text)
    await _emit(request, t, "steer")
    return t.to_dict()


class ClaimIn(BaseModel):
    project_id: str | None = None


@router.post("/tasks/claim-next")
async def claim_next(body: ClaimIn, request: Request, principal: Principal = Depends(get_principal)):
    """Un worker reclama la siguiente tarea en cola (cualquier token válido)."""
    t = request.app.state.tasks.claim_next(project_id=body.project_id, worker=principal.subject)
    if t is None:
        return {"task": None}
    await _emit(request, t, "claimed")
    return {"task": t.to_dict()}


class ProgressIn(BaseModel):
    text: str = ""
    status: str | None = None       # working | awaiting_approval | done | failed
    result: str = ""


@router.post("/tasks/{task_id}/progress")
async def task_progress(task_id: str, body: ProgressIn, request: Request,
                        principal: Principal = Depends(get_principal)):
    """El worker reporta avance/estado. Se difunde al chat del admin."""
    tasks = request.app.state.tasks
    t = tasks.get(task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    if body.text:
        t.add_message("worker", body.text)
    if body.status:
        tasks.set_status(task_id, body.status, result=body.result)
    await _emit(request, t, "progress")
    return t.to_dict()


async def _emit(request: Request, task, kind: str) -> None:
    last = task.thread[-1]["text"] if task.thread else ""
    await request.app.state.dispatcher.emit(EventType.TASK_UPDATED, {
        "project_id": task.project_id, "task_id": task.task_id, "title": task.title,
        "status": task.status, "kind": kind, "signals": [last[:160]] if last else [],
        "severity": "moderate" if kind in ("progress", "claimed") else "simple"})
