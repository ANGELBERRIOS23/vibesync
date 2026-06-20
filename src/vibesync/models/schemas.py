"""Modelos de dominio compartidos: identidades, intents, conflictos, resoluciones.

Estos tipos son el "lenguaje común" entre la capa WebSocket, el servidor MCP,
el router de LLMs y el motor de eventos.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# ── Identidad / Zero-Trust ──────────────────────────────────────────────────
class Principal(BaseModel):
    """Quién realiza una acción. Se deriva del JWT validado y viaja en la auditoría."""

    subject: str = Field(description="ID único del agente o usuario (claim `sub`).")
    role: str = Field(default="guest", description="host | agent | guest")
    session_id: str = Field(description="Sesión de orquestación a la que pertenece.")
    project_id: str | None = Field(
        default=None, description="Proyecto al que pertenece la conexión (multi-proyecto)."
    )
    agent_kind: str | None = Field(
        default=None, description="claude-code | cursor | custom | ..."
    )
    issued_by: str | None = Field(
        default=None, description="`sub` del Host que emitió un token de invitado."
    )


# ── Cambios e Intents (el "Intent" del protocolo MCP) ───────────────────────
class ChangeOp(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    RENAME = "rename"


class FileChange(BaseModel):
    """Mutación propuesta sobre un único archivo del árbol de estado."""

    path: str
    op: ChangeOp
    # Hash del contenido base sobre el que el agente planificó (control optimista).
    base_hash: str | None = None
    # Contenido propuesto (para create/update). Se analiza en el sandbox de AST.
    proposed_content: str | None = None
    rename_to: str | None = None


class IntentKind(str, Enum):
    """Tipos de intención que un agente local envía ANTES de tocar su disco."""

    RESERVE = "reserve"        # bloqueo optimista de rutas
    PROPOSE = "propose"        # propone cambios; el Host valida contra el árbol
    COMMIT = "commit"          # consolida cambios ya aprobados → push trunk
    RELEASE = "release"        # libera rutas reservadas
    SYNC = "sync"              # solicita el snapshot actual del árbol


class Intent(BaseModel):
    """Mensaje MCP que el agente local envía al Host antes de actuar en disco."""

    intent_id: str
    kind: IntentKind
    session_id: str
    # Versión del árbol sobre la que el agente planificó (para detectar staleness).
    base_version: int = 0
    changes: list[FileChange] = Field(default_factory=list)
    # Texto libre opcional con el "porqué" del agente (útil para el LLM resolver).
    rationale: str | None = None


# ── Conflictos y resoluciones ───────────────────────────────────────────────
class ConflictSeverity(str, Enum):
    """Severidad estimada por el clasificador; gobierna el enrutado de LLM."""

    NONE = "none"
    TRIVIAL = "trivial"        # sin solape real → fast-path, sin LLM
    SIMPLE = "simple"          # solape textual menor → modelo económico
    MODERATE = "moderate"      # solape relevante → modelo económico/medio
    SEVERE = "severe"          # colisión estructural → reservar Claude


class ConflictReport(BaseModel):
    """Resultado del análisis de pre-vuelo de un Intent contra el árbol."""

    has_conflict: bool
    severity: ConflictSeverity = ConflictSeverity.NONE
    # Score continuo 0..1 que produce el clasificador.
    complexity_score: float = 0.0
    conflicting_paths: list[str] = Field(default_factory=list)
    stale_paths: list[str] = Field(default_factory=list)
    locked_paths: list[str] = Field(default_factory=list)
    # Señales estructurales detectadas (defs/clases/imports tocados).
    structural_signals: list[str] = Field(default_factory=list)
    detail: str | None = None


class ResolutionStrategy(str, Enum):
    ACCEPT = "accept"          # aplicar tal cual (sin conflicto)
    REBASE = "rebase"          # re-aplicar sobre la versión vigente
    MERGE = "merge"            # fusión asistida por LLM
    REJECT = "reject"          # rechazar; el agente debe re-sincronizar
    ESCALATE = "escalate"      # requiere intervención humana


class Resolution(BaseModel):
    """Decisión final sobre un Intent en conflicto."""

    intent_id: str
    strategy: ResolutionStrategy
    accepted_changes: list[FileChange] = Field(default_factory=list)
    # Modelo de LLM que tomó la decisión (auditoría / costos).
    decided_by_model: str | None = None
    confidence: float = 0.0
    explanation: str | None = None
    new_version: int | None = None
