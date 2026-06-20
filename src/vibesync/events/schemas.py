"""Esquemas de eventos y payloads de webhook.

El payload está diseñado para ser consumido por plataformas de automatización
visual (n8n, Make, Zapier): estructura plana y predecible, `event` como
discriminador de nivel superior, y un bloque `data` autocontenido con todo el
contexto del error para poder ramificar el flujo sin llamadas extra.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from vibesync.models.schemas import ConflictSeverity


class EventType(str, Enum):
    """Tipos de evento que el despachador puede emitir."""

    COLLISION_DETECTED = "collision.detected"
    COLLISION_RESOLVED = "collision.resolved"
    ANOMALY_DETECTED = "anomaly.detected"
    SANDBOX_REJECTED = "sandbox.rejected"
    INTENT_COMMITTED = "intent.committed"
    PUSH_COMPLETED = "git.push_completed"
    MERGE_VERIFIED = "merge.verified"      # fusión semántica + tests OK
    MERGE_FAILED = "merge.failed"          # no fusionable o verificación falló
    APPROVAL_REQUIRED = "approval.required"  # commit retenido: necesita visto bueno humano
    APPROVAL_RESOLVED = "approval.resolved"  # un humano aprobó/rechazó
    COST_ALERT = "cost.alert"              # gasto del proyecto cerca/encima del tope
    TASK_UPDATED = "task.updated"          # remote-control: avance/estado de una tarea


class ActorRef(BaseModel):
    """Quién originó el evento (para trazabilidad en el webhook)."""

    subject: str
    role: str
    agent_kind: str | None = None
    session_id: str


class CollisionContext(BaseModel):
    """Contexto enriquecido de una colisión (cuerpo de `data`)."""

    intent_id: str
    severity: ConflictSeverity
    complexity_score: float = Field(ge=0.0, le=1.0)
    conflicting_paths: list[str] = Field(default_factory=list)
    stale_paths: list[str] = Field(default_factory=list)
    locked_paths: list[str] = Field(default_factory=list)
    structural_signals: list[str] = Field(default_factory=list)
    base_version: int
    current_version: int
    actor: ActorRef
    # Si ya se resolvió, qué modelo decidió y cómo (para `collision.resolved`).
    resolved_by_model: str | None = None
    resolution_strategy: str | None = None
    human_intervention_required: bool = False
    detail: str | None = None


class AnomalyContext(BaseModel):
    """Contexto de un comportamiento anómalo (rate, sandbox, patrón sospechoso)."""

    anomaly_kind: str               # rate_spike | sandbox_violation | loop | ...
    actor: ActorRef
    severity: ConflictSeverity = ConflictSeverity.MODERATE
    signals: list[str] = Field(default_factory=list)
    detail: str | None = None


class WebhookEnvelope(BaseModel):
    """Sobre estándar de un webhook saliente.

    Los consumidores (n8n) deben ramificar por `event`; `data` es la carga útil
    específica del evento. La firma HMAC viaja en cabeceras, no en el cuerpo.
    """

    id: str
    type: str = "event"
    api_version: str = "2026-06-01"
    event: EventType
    created_at: str                 # ISO-8601 UTC del instante del hecho
    source: str = "vibesync"
    environment: str = "dev"
    data: dict                      # CollisionContext | AnomalyContext serializado
