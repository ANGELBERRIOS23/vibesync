"""Comandos de admin para el agente central (vía Telegram/WhatsApp).

SOLO los destinatarios con rol ``admin`` llegan aquí — el gating de identidad se
hace en la ruta (``RecipientStore.is_admin``) ANTES de invocar ``handle``. Son
comandos de **solo lectura**: estado, proyectos, pendientes y hallazgos. A
propósito NO exponemos operaciones destructivas por chat (seguridad).
"""
from __future__ import annotations

import html

_HELP = (
    "🤖 <b>VibeSync — comandos</b>\n"
    "/status — versiones y costo por proyecto\n"
    "/projects — proyectos y a dónde hacen push\n"
    "/pending [proyecto] — cambios sostenidos sin sincronizar\n"
    "/reviews [proyecto] — últimos hallazgos de auditoría/seguridad\n"
    "/help — esta ayuda"
)


def _esc(value: object) -> str:
    return html.escape(str(value), quote=False)


def _known_projects(state) -> list[str]:
    ids = set((getattr(state, "state_store", None).versions() if getattr(state, "state_store", None) else {}))
    registry = getattr(state, "projects", None)
    if registry is not None:
        ids.update(p.project_id for p in registry.list())
    return sorted(ids) or ["_default"]


def handle(text: str, *, app) -> str:
    """Resuelve un comando de admin y devuelve la respuesta (HTML para Telegram)."""
    parts = (text or "").strip().split()
    if not parts:
        return _HELP
    cmd = parts[0].lstrip("/").lower().split("@")[0]   # admite /status@MiBot
    arg = parts[1] if len(parts) > 1 else None
    state = app.state

    if cmd in ("help", "start"):
        return _HELP

    if cmd == "status":
        versions = state.state_store.versions()
        costs = state.cost_ledger.snapshot() if hasattr(state, "cost_ledger") else {}
        if not versions:
            return "Sin proyectos activos todavía."
        out = ["📊 <b>Estado</b>"]
        for pid, ver in versions.items():
            spent = (costs.get(pid) or {}).get("usd", 0.0)
            out.append(f"• <code>{_esc(pid)}</code> v{ver} — ${spent:.4f}")
        return "\n".join(out)

    if cmd == "projects":
        projects = state.projects.list()
        if not projects:
            return "No hay proyectos registrados."
        out = ["📁 <b>Proyectos</b>"]
        for p in projects:
            dest = p.remote or ("nube central" if p.push_mode == "cloud" else "host/IDE")
            out.append(f"• <code>{_esc(p.project_id)}</code> [{_esc(p.push_mode)}] → {_esc(dest)}")
        return "\n".join(out)

    if cmd == "pending":
        pids = [arg] if arg else _known_projects(state)
        out: list[str] = []
        for pid in pids:
            for u in state.pending.list(pid):
                files = ", ".join(u.incoming_files[:5]) or "—"
                out.append(f"• <code>{_esc(pid)}</code> [{_esc(u.kind)}] {_esc(u.reason)} "
                           f"(archivos: {_esc(files)})")
        return "⏳ <b>Pendientes</b>\n" + "\n".join(out) if out else "Nada pendiente. ✅"

    if cmd == "reviews":
        pids = [arg] if arg else _known_projects(state)
        out = []
        for pid in pids:
            for r in state.reviews.list(pid, limit=5):
                out.append(f"• [{_esc(r.severity)}] <b>{_esc(r.title)}</b> "
                           f"<code>{_esc(pid)}</code> — {_esc(r.kind)} por {_esc(r.author)}")
        return "🔎 <b>Hallazgos</b>\n" + "\n".join(out) if out else "Sin hallazgos registrados."

    return f"Comando no reconocido: <code>{_esc(cmd)}</code>\n\n{_HELP}"


def build_standup(app) -> str:
    """Resumen ejecutivo para el chat: estado, gasto, pendientes y hallazgos."""
    state = app.state
    versions = state.state_store.versions()
    costs = state.cost_ledger.snapshot() if hasattr(state, "cost_ledger") else {}
    out = ["🌅 <b>VibeSync — resumen</b>"]
    if versions:
        for pid, ver in versions.items():
            spent = (costs.get(pid) or {}).get("usd", 0.0)
            out.append(f"• <code>{_esc(pid)}</code> v{ver} — ${spent:.4f}")
    else:
        out.append("• sin proyectos activos")
    approvals = getattr(state, "approvals", None)
    pend = approvals.list(status="pending") if approvals else []
    out.append(f"🔐 aprobaciones pendientes: <b>{len(pend)}</b>")
    tasks = getattr(state, "tasks", None)
    live = [t for t in (tasks.list() if tasks else []) if t.status not in ("done", "cancelled")]
    out.append(f"🗂️ tareas abiertas: <b>{len(live)}</b>")
    for pid in _known_projects(state):
        for r in state.reviews.list(pid, limit=3):
            out.append(f"🔎 [{_esc(r.severity)}] {_esc(r.title)} <code>{_esc(pid)}</code>")
    return "\n".join(out)
