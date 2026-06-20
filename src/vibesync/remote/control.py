"""Cerebro del remote-control: enruta lo que el admin manda por chat.

Un mensaje entrante de un **admin** (ya verificado en la ruta) puede ser:
  * `/approve <id>` / `/reject <id>`  → resuelve un commit retenido,
  * `/approvals`                      → lista lo pendiente,
  * `/tasks` · `/task <id>` · `/cancel <id>` · `/new <texto>` → tareas,
  * cualquier otro comando de lectura (`/status`…) → delega en notify.commands,
  * **texto libre**                   → pídele algo al agente: dirige la tarea
                                         activa o crea una nueva.

La ejecución la hace un *worker* (cualquier harness vía MCP/HTTP); aquí solo se
coordina. Es el equivalente —desde WhatsApp/Telegram— al diff-con-approve/reject
del remote control de Claude.
"""
from __future__ import annotations

import html

from vibesync.events.schemas import EventType
from vibesync.models.schemas import Principal
from vibesync.notify import commands

_APPROVE = {"approve", "ok", "aprobar", "si", "sí"}
_REJECT = {"reject", "no", "rechazar"}


def _esc(v: object) -> str:
    return html.escape(str(v), quote=False)


def _admin_principal(channel: str, address: str) -> Principal:
    # El admin ya pasó el gating de la ruta; actúa con rol host para esta acción.
    return Principal(subject=f"{channel}:{address}", role="host",
                     session_id="remote-control", project_id=None)


def _resolve_project(state, channel: str, address: str) -> str:
    """Proyecto destino para una tarea pedida por chat."""
    for r in state.recipients.list():
        if r.channel == channel and r.address == address and r.project_id:
            return r.project_id
    projects = state.projects.list()
    if len(projects) == 1:
        return projects[0].project_id
    return projects[-1].project_id if projects else "_default"


async def handle_inbound(app, *, channel: str, address: str, text: str) -> str:
    state = app.state
    principal = _admin_principal(channel, address)
    parts = (text or "").strip().split()
    if not parts:
        return commands.handle("/help", app=app)
    cmd = parts[0].lstrip("/").lower().split("@")[0]
    arg = parts[1] if len(parts) > 1 else None
    rest = text.split(None, 1)[1] if len(parts) > 1 else ""

    # ── Aprobaciones (HITL) ──────────────────────────────────────────────────
    if cmd in _APPROVE or cmd in _REJECT:
        if not arg:
            return f"Uso: /{'approve' if cmd in _APPROVE else 'reject'} &lt;id&gt;"
        res = await state.processor.resolve_approval(
            arg, approved=cmd in _APPROVE, principal=principal)
        if res.get("error"):
            return f"⚠️ {_esc(res['error'])}"
        if res["status"] == "approved":
            return f"✅ Aprobado <code>{_esc(arg)}</code> → consolidado v{res.get('version')}."
        return f"🚫 Rechazado <code>{_esc(arg)}</code>. Cambios descartados."

    if cmd == "approvals":
        pend = state.approvals.list(status="pending")
        if not pend:
            return "No hay aprobaciones pendientes. ✅"
        out = ["🔐 <b>Pendientes de aprobar</b>"]
        for a in pend:
            out.append(f"• <code>{_esc(a.approval_id)}</code> — {_esc(', '.join(a.reasons)[:120])}")
        return "\n".join(out)

    # ── Tareas (remote-control) ──────────────────────────────────────────────
    if cmd == "tasks":
        pid = _resolve_project(state, channel, address)
        live = state.tasks.list(project_id=pid)
        if not live:
            return "Sin tareas. Mándame texto y creo una."
        out = ["🗂️ <b>Tareas</b>"]
        for t in live[-10:]:
            out.append(f"• <code>{_esc(t.task_id)}</code> [{_esc(t.status)}] {_esc(t.title)}")
        return "\n".join(out)

    if cmd == "task" and arg:
        t = state.tasks.get(arg)
        if not t:
            return "No encontré esa tarea."
        tail = "\n".join(f"  {_esc(m['role'])}: {_esc(m['text'][:160])}" for m in t.thread[-4:])
        return (f"🗂️ <b>{_esc(t.title)}</b> <code>{_esc(t.task_id)}</code>\n"
                f"estado: <b>{_esc(t.status)}</b> · worker: {_esc(t.assignee or '—')}\n{tail}")

    if cmd == "cancel" and arg:
        t = state.tasks.set_status(arg, "cancelled")
        return f"🛑 Tarea <code>{_esc(arg)}</code> cancelada." if t else "No encontré esa tarea."

    if cmd in ("new", "nueva") and rest:
        return _create_task(state, principal, channel, address, rest)

    # ── Otros comandos de SOLO lectura ───────────────────────────────────────
    if text.strip().startswith("/"):
        return commands.handle(text, app=app)

    # ── Texto libre: dirige la tarea activa o crea una nueva ─────────────────
    pid = _resolve_project(state, channel, address)
    active = state.tasks.active_for(pid)
    if active is not None:
        active.add_message("admin", text)
        await _emit_task(state, active, "steer")
        return (f"💬 Anotado en <b>{_esc(active.title)}</b> "
                f"<code>{_esc(active.task_id)}</code>. El worker lo tomará.")
    return _create_task(state, principal, channel, address, text)


def _create_task(state, principal, channel, address, text) -> str:
    pid = _resolve_project(state, channel, address)
    title = text.strip().splitlines()[0][:80]
    t = state.tasks.create(project_id=pid, title=title, instruction=text,
                           created_by=principal.subject)
    return (f"🆕 Tarea creada <code>{_esc(t.task_id)}</code> en <code>{_esc(pid)}</code>: "
            f"<b>{_esc(title)}</b>\nUn worker la reclamará. Sigue con /task {t.task_id}")


async def _emit_task(state, task, kind: str) -> None:
    await state.dispatcher.emit(EventType.TASK_UPDATED, {
        "project_id": task.project_id, "task_id": task.task_id, "title": task.title,
        "status": task.status, "kind": kind, "severity": "simple"})
