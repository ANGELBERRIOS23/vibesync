"""Contexto del proyecto para el agente: a dónde va el push, modo, IA on/off.

Clave para que el agente (en host o en nube) sepa **dónde aterrizan sus
cambios** y se comporte en consecuencia (no hacer `git push` directo, usar los
intents de VibeSync, etc.).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(tags=["context"])


@router.get("/context")
def project_context(request: Request, principal: Principal = Depends(get_principal)):
    pid = principal.project_id or "_default"
    settings = request.app.state.settings
    project = request.app.state.projects.get(pid)
    push_mode = project.push_mode if project else "cloud"
    remote = project.remote if project else None
    central_pushes = push_mode == "cloud"
    where = (("el servidor central (nube) consolida y hace push a " + (remote or "el remoto Git"))
             if central_pushes else
             ("el HOST (su IDE) hace push a " + (remote or "su Git; el central solo coordina")))
    return {
        "project_id": pid,
        "role": principal.role,
        "agent_kind": principal.agent_kind,
        "push_mode": push_mode,
        "push_to": remote,
        "central_pushes": central_pushes,
        "trunk": project.trunk if project else "main",
        "ai_enabled": settings.ai_enabled,
        "host_url": settings.public_url.rstrip("/"),
        "how_to_work": (
            "Coordina TODO cambio por VibeSync: usa vibesync_sync antes de editar y "
            "vibesync_propose/commit para escribir; NO hagas `git push` directo. "
            f"Al consolidar, {where}."
        ),
    }
