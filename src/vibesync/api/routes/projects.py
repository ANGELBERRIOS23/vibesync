"""Administración de proyectos (multi-proyecto). Registrar = solo Host.

Al registrar un proyecto con `mirror_path`, el servidor clona el repo (su
ESPEJO) para "tener todo el código" y poder hacer pull en cada webhook.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.git import mirror
from vibesync.models.schemas import Principal
from vibesync.projects import Project

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    project_id: str
    name: str
    remote: str                  # URL/ruta del repo (GitHub/… o bare local)
    trunk: str = "main"
    mirror_path: str | None = None
    auth_token: str | None = None  # token para repos privados (no se devuelve)
    auto_sync: bool = True
    push_mode: str = "cloud"       # "cloud" (central empuja) | "host" (tu IDE empuja)


class AutoSyncToggle(BaseModel):
    enabled: bool


class ModelPolicyIn(BaseModel):
    # Piso de tier (0 = sin piso; 3 = exige el modelo más capaz, p. ej. Claude).
    tier_floor: int = 0
    # Proveedor preferido si es elegible (vacío = el router elige por costo).
    provider: str = ""


def _require_host(principal: Principal) -> None:
    if principal.role != "host":
        raise HTTPException(status_code=403, detail="Solo un Host (admin) puede gestionar proyectos.")


@router.post("")
def create_project(
    body: ProjectCreate,
    request: Request,
    principal: Principal = Depends(get_principal),
):
    _require_host(principal)
    registry = request.app.state.projects
    if body.project_id in registry:
        raise HTTPException(status_code=409, detail="El proyecto ya existe.")

    project = Project(
        project_id=body.project_id, name=body.name, remote=body.remote,
        trunk=body.trunk, mirror_path=body.mirror_path,
        auth_token=body.auth_token, auto_sync=body.auto_sync, push_mode=body.push_mode,
    )
    # Clona el espejo del servidor (si se pidió) y fija el commit vigente.
    if project.mirror_path:
        try:
            mirror.clone_or_open(project.remote, project.mirror_path, project.trunk,
                                 token=project.auth_token)
            project.head_commit = mirror.head_commit(project.mirror_path)
        except mirror.GitError as exc:
            raise HTTPException(status_code=400, detail=f"No se pudo clonar el espejo: {exc}")
    registry.register(project)
    return project.to_public()


@router.post("/{project_id}/auto_sync")
def toggle_auto_sync(
    project_id: str,
    body: AutoSyncToggle,
    request: Request,
    principal: Principal = Depends(get_principal),
):
    """Habilita/deshabilita la sincronización en tiempo real de un repo (admin)."""
    _require_host(principal)
    project = request.app.state.projects.get(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    project.auto_sync = body.enabled
    return project.to_public()


@router.post("/{project_id}/model-policy")
def set_model_policy(
    project_id: str,
    body: ModelPolicyIn,
    request: Request,
    principal: Principal = Depends(get_principal),
):
    """Política de modelo por proyecto: piso de tier y proveedor preferido (admin)."""
    _require_host(principal)
    project = request.app.state.projects.get(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    project.model_tier_floor = max(0, min(3, body.tier_floor))
    project.model_provider = body.provider.strip()
    return project.to_public()


@router.get("")
def list_projects(request: Request, principal: Principal = Depends(get_principal)):
    return {"projects": [p.to_public() for p in request.app.state.projects.list()]}


@router.get("/{project_id}")
def get_project(project_id: str, request: Request, principal: Principal = Depends(get_principal)):
    project = request.app.state.projects.get(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return project.to_public()
