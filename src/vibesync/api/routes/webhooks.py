"""Webhook ENTRANTE de Git (GitHub / GitLab / Gitea → VibeSync).

Cuando alguien hace push, el proveedor llama aquí. VibeSync:
  1. (en background) actualiza su ESPEJO (`git pull`) — "tiene el código",
  2. incrementa la versión del proyecto,
  3. DIFUNDE `git_update` por WebSocket a los IDEs → auto-pull.

Endurecido para producción:
  * responde 202 al instante y hace el trabajo pesado en background
    (GitHub corta los webhooks lentos a ~10s),
  * **lock por proyecto** para que pushes simultáneos no corrompan el espejo,
  * acepta firmas estilo GitHub (`X-Hub-Signature-256: sha256=…`), Gitea
    (`X-Gitea-Signature: <hex>`) y GitLab (`X-Gitlab-Token: <secret>`),
  * respeta el flag `auto_sync` del proyecto.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from vibesync.git import mirror
from vibesync.sync.protocol import git_update_message

router = APIRouter(tags=["webhooks"])


def _verify(secret: str, *, gitlab_token: str | None, signature: str | None, body: bytes) -> bool:
    # GitLab: token compartido en claro (no HMAC).
    if gitlab_token is not None:
        return hmac.compare_digest(gitlab_token, secret)
    if not signature:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # GitHub/propio: "sha256=<hex>"; Gitea: "<hex>" pelado.
    return any(hmac.compare_digest(signature, c) for c in (f"sha256={digest}", digest))


def _project_from_repo(payload: dict, registry) -> str | None:
    repo = (payload.get("repository") or {}).get("full_name")
    if not repo:
        return None
    for p in registry.list():
        if p.remote.endswith(repo) or p.name == repo:
            return p.project_id
    return None


async def _process(app, project, payload: dict) -> None:
    """Trabajo pesado: pull del espejo + broadcast. Serializado por proyecto."""
    lock = app.state.git_locks.setdefault(project.project_id, asyncio.Lock())
    async with lock:
        new_commit = payload.get("after")
        subject = "(push remoto)"
        if project.mirror_path:
            try:
                new_commit = await asyncio.to_thread(
                    mirror.pull_ff, project.mirror_path, project.trunk, project.auth_token)
                subject = await asyncio.to_thread(mirror.head_subject, project.mirror_path)
            except mirror.GitError:
                return  # no romper el webhook por un fallo transitorio de git
        project.version += 1
        if new_commit:
            project.head_commit = new_commit
        await app.state.connections.broadcast_to_project(
            project.project_id,
            git_update_message(project.project_id, project.head_commit or "",
                               project.trunk, subject, project.version),
        )


@router.post("/webhooks/git")
async def git_inbound(
    request: Request,
    background_tasks: BackgroundTasks,
    x_vibesync_signature: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),   # GitHub
    x_gitea_signature: str | None = Header(default=None),     # Gitea
    x_gitlab_token: str | None = Header(default=None),        # GitLab
):
    raw = await request.body()
    settings = request.app.state.settings
    registry = request.app.state.projects

    signature = x_vibesync_signature or x_hub_signature_256 or x_gitea_signature
    if not _verify(settings.webhook_signing_secret, gitlab_token=x_gitlab_token,
                   signature=signature, body=raw):
        raise HTTPException(status_code=401, detail="Firma de webhook inválida.")

    payload = await request.json()
    project_id = payload.get("project_id") or _project_from_repo(payload, registry)
    if not project_id or project_id not in registry:
        raise HTTPException(status_code=404, detail="Proyecto desconocido.")
    project = registry.get(project_id)
    if not project.auto_sync:
        return {"status": "ignored", "reason": "auto_sync deshabilitado para este proyecto"}

    # Responder rápido; el pull + broadcast ocurren en background.
    background_tasks.add_task(_process, request.app, project, payload)
    return {"status": "accepted", "project_id": project_id}
