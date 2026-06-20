"""Métricas en vivo: versión del árbol, costo (FinOps) y proyectos."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(tags=["metrics"])


@router.get("/metrics")
def metrics(request: Request, principal: Principal = Depends(get_principal)):
    app = request.app
    versions = app.state.state_store.versions()
    return {
        "root_version": max(versions.values(), default=0),
        "state_versions": versions,
        "cost": app.state.cost_ledger.snapshot(),
        "projects": [p.to_public() for p in app.state.projects.list()],
        "connections": {p.project_id: app.state.connections.project_count(p.project_id)
                        for p in app.state.projects.list()},
    }
