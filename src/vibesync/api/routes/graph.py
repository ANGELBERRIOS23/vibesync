"""Grafo de contexto del proyecto: visualización + contexto compacto (tokens)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(tags=["graph"])


@router.get("/graph")
def graph(request: Request, principal: Principal = Depends(get_principal)):
    """Grafo completo (archivos·símbolos·notas·commits) para visualizar."""
    pid = principal.project_id or "_default"
    return request.app.state.context_graph.build(pid)


@router.get("/graph/context")
def graph_context(request: Request, paths: str = "",
                  principal: Principal = Depends(get_principal)):
    """Contexto compacto y relevante para `paths` (CSV) — ahorra tokens al agente."""
    pid = principal.project_id or "_default"
    plist = [p.strip() for p in paths.split(",") if p.strip()]
    return request.app.state.context_graph.context_for(pid, plist)
