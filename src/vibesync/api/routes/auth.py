"""Emisión de tokens: bootstrap del Host y JWTs efímeros de Guest.

`POST /auth/host`  — público; el Host se autentica con un *bootstrap token*
                     fuera de banda y obtiene su JWT.
`POST /auth/guest` — requiere un JWT de Host válido; emite un invitado efímero
                     atado a la sesión y al Host emisor (cadena de custodia).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from vibesync.api.deps import get_audit, get_jwt_manager, get_principal, get_settings_dep
from vibesync.auth.jwt import JWTManager
from vibesync.config import Settings
from vibesync.models.schemas import Principal
from vibesync.security.audit import AuditLog
from pydantic import BaseModel

router = APIRouter(prefix="/auth", tags=["auth"])


class HostTokenRequest(BaseModel):
    subject: str
    session_id: str
    bootstrap_token: str
    project_id: str | None = None


class GuestTokenRequest(BaseModel):
    session_id: str | None = None
    agent_kind: str | None = None
    subject: str | None = None
    project_id: str | None = None


@router.post("/host")
def issue_host_token(
    body: HostTokenRequest,
    jwt: JWTManager = Depends(get_jwt_manager),
    settings: Settings = Depends(get_settings_dep),
):
    # Validación constante del bootstrap (token de arranque del Host).
    if body.bootstrap_token != settings.host_bootstrap_token:
        raise HTTPException(status_code=403, detail="Bootstrap token inválido.")
    bundle = jwt.issue_host_token(
        subject=body.subject, session_id=body.session_id, project_id=body.project_id
    )
    return bundle.to_dict()


@router.post("/guest")
def issue_guest_token(
    body: GuestTokenRequest,
    principal: Principal = Depends(get_principal),
    jwt: JWTManager = Depends(get_jwt_manager),
    audit: AuditLog = Depends(get_audit),
):
    if principal.role != "host":
        raise HTTPException(status_code=403, detail="Solo un Host puede emitir invitados.")
    bundle = jwt.issue_guest_token(
        session_id=body.session_id or principal.session_id,
        issued_by=principal.subject,
        agent_kind=body.agent_kind,
        subject=body.subject,
        project_id=body.project_id or principal.project_id,
    )
    audit.record(
        action="auth.issue_guest",
        principal=principal,
        detail={"guest": bundle.principal.subject, "agent_kind": body.agent_kind},
    )
    return bundle.to_dict()
