"""Endpoints de revisiones/hallazgos (para agentes de auditoría/seguridad)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.events.schemas import ActorRef, AnomalyContext, EventType
from vibesync.models.schemas import Principal
from vibesync.sync.protocol import collision_alert_message

router = APIRouter(prefix="/reviews", tags=["reviews"])


class ReviewIn(BaseModel):
    kind: str = "review"
    severity: str = "medium"
    title: str
    detail: str = ""
    paths: list[str] = []


@router.post("")
async def add_review(body: ReviewIn, request: Request, principal: Principal = Depends(get_principal)):
    pid = principal.project_id or "_default"
    review = request.app.state.reviews.add(
        project_id=pid, author=principal.subject, kind=body.kind, severity=body.severity,
        title=body.title, detail=body.detail, paths=body.paths)
    # Difunde a webhooks (n8n/Slack) y al Mission Control / IDEs del proyecto.
    await request.app.state.dispatcher.emit(EventType.ANOMALY_DETECTED, AnomalyContext(
        anomaly_kind=f"review:{body.kind}",
        actor=ActorRef(subject=principal.subject, role=principal.role,
                       agent_kind=principal.agent_kind, session_id=principal.session_id),
        signals=[f"[{body.severity}] {body.title}"], detail=body.detail))
    await request.app.state.connections.broadcast_to_project(
        pid, collision_alert_message({"review": review.to_dict()}))
    return review.to_dict()


@router.get("")
def list_reviews(request: Request, limit: int = 50, principal: Principal = Depends(get_principal)):
    pid = principal.project_id or "_default"
    return {"project_id": pid, "reviews": [r.to_dict() for r in request.app.state.reviews.list(pid, limit=limit)]}
