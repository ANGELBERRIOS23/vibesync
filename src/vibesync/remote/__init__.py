"""Remote-control de VibeSync: aprobaciones y tareas dirigibles desde cualquier
dispositivo (WhatsApp/Telegram/CLI), ejecutadas por cualquier harness vía MCP.

Inspirado en el *remote control* de Claude Code (el móvil es una ventana; la
ejecución sigue en un worker), pero **agnóstico de transporte y de IDE**: el
worker puede ser Claude Code, Codex, un agente de Antigravity, openclaw/hermes o
tu script — todos hablan MCP/HTTP con VibeSync.
"""
from __future__ import annotations

from vibesync.remote.approvals import ApprovalRequest, ApprovalStore
from vibesync.remote.tasks import RemoteTask, TaskStore

__all__ = ["ApprovalRequest", "ApprovalStore", "RemoteTask", "TaskStore"]
