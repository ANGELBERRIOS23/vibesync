"""Endpoint de salud (público)."""
from __future__ import annotations

from fastapi import APIRouter, Request

from vibesync import ATTRIBUTION_NOTICE, __version__

router = APIRouter(tags=["meta"])


@router.get("/health")
def health(request: Request):
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": __version__,
        "environment": settings.environment,
        "projects": len(request.app.state.projects.list()),
        "state_versions": request.app.state.state_store.versions(),
        "attribution": ATTRIBUTION_NOTICE,
    }
