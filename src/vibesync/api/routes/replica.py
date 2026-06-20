"""Sincronización entre réplicas (CRDT). Permite escalar a varios nodos VibeSync.

Un nodo exporta su estado CRDT (`GET /replica/export`) y otro lo fusiona
(`POST /replica/merge`); ambos convergen sin coordinación central. En
producción, autentica este canal con un secreto compartido entre réplicas.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(prefix="/replica", tags=["replica"])


class MergeIn(BaseModel):
    crdt: dict


@router.get("/export")
def export(request: Request, principal: Principal = Depends(get_principal)):
    rep = request.app.state.replication
    pid = principal.project_id or "_default"
    return {"replica_id": rep.replica_id, "project_id": pid, "crdt": rep.export(pid)}


@router.post("/merge")
def merge(body: MergeIn, request: Request, principal: Principal = Depends(get_principal)):
    rep = request.app.state.replication
    pid = principal.project_id or "_default"
    return {"replica_id": rep.replica_id, "project_id": pid,
            "converged_state": rep.merge(pid, body.crdt)}


@router.get("/state")
def state(request: Request, principal: Principal = Depends(get_principal)):
    rep = request.app.state.replication
    pid = principal.project_id or "_default"
    return {"replica_id": rep.replica_id, "project_id": pid, "state": rep.state(pid)}
