"""Punto de entrada de la app FastAPI de VibeSync.

Ensambla los componentes en el ``lifespan`` y los guarda en ``app.state`` para
inyección vía dependencias. Expone ``app`` (para ``uvicorn vibesync.main:app``)
y ``run()`` (script ``vibesync``).

Powered by VibeSync — creado originalmente por Angel Berrios.
https://github.com/ANGELBERRIOS23/vibesync
(Aviso de atribución exigido por la AGPLv3 §7(b); no eliminar.)
"""
from __future__ import annotations

import contextlib
import secrets
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from vibesync import ATTRIBUTION_NOTICE, __version__
from vibesync.api import ws as ws_module
from vibesync.api.routes import (
    auth, context, dashboard, graph, health, history, integrations, intents, memory, metrics,
    projects, remote, replica, reviews, share, source, sync, webhooks,
)
from vibesync.auth.jwt import JWTManager
from vibesync.auth.middleware import JWTAuthMiddleware
from vibesync.conflict.classifier import ConflictClassifier
from vibesync.conflict.merger import SemanticMerger
from vibesync.conflict.resolver import ConflictResolver
from vibesync.config import get_settings
from vibesync.contextgraph import ContextGraph
from vibesync.core.persistence import StatePersister
from vibesync.core.state_store import StateStore
from vibesync.crdt import ReplicationManager
from vibesync.events.dispatcher import EventDispatcher
from vibesync.finops import CostLedger
from vibesync.history import HistoryStore
from vibesync.invites import InviteStore
from vibesync.reviews import ReviewStore
from vibesync.memory import TeamMemory
from vibesync.policy import PolicyEngine
from vibesync.events.webhooks import WebhookSender
from vibesync.git.base import build_git_provider
from vibesync.mcp.server import IntentProcessor
from vibesync.notify import Notifier, RecipientStore
from vibesync.projects import ProjectRegistry
from vibesync.remote import ApprovalStore, TaskStore
from vibesync.routing.llm_router import LLMRouter
from vibesync.sync.pending import PendingSyncStore
from vibesync.verify import Verifier
from vibesync.security.ast_sandbox import ASTSandbox
from vibesync.security.audit import AuditLog


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings

    # Núcleo (multi-repo: un árbol de estado por proyecto)
    state_store = StateStore()
    sandbox = ASTSandbox(allowed_dependencies=settings.allowed_dependencies)
    classifier = ConflictClassifier()
    router = LLMRouter.from_settings(settings)
    resolver = ConflictResolver(router)
    merger = SemanticMerger(router, ai_enabled=settings.ai_enabled)
    verifier = Verifier(settings.verify_command)
    audit = AuditLog(path=settings.audit_path)
    cost_ledger = CostLedger()
    policy = PolicyEngine(protected_paths=settings.protected_paths,
                          budget_usd=settings.project_budget_usd)
    team_memory = TeamMemory(path=settings.memory_path)
    replica_id = settings.replica_id or f"node-{secrets.token_hex(4)}"
    replication = ReplicationManager(replica_id)
    history = HistoryStore()
    context_graph = ContextGraph(projects=app.state.projects, state_store=state_store,
                                 history=history, memory=team_memory)

    # Eventos / webhooks
    webhook_sender = WebhookSender(
        targets=settings.webhook_targets,
        signing_secret=settings.webhook_signing_secret,
        timeout=settings.webhook_timeout_seconds,
        max_retries=settings.webhook_max_retries,
    )
    dispatcher = EventDispatcher(
        webhook_sender=webhook_sender, environment=settings.environment
    )
    dispatcher.start()

    # Mensajería: el agente central avisa por Telegram/WhatsApp/webhook ante
    # cada evento notable (se suscribe al dispatcher). Los destinatarios los
    # administra el Host (app.state.recipients, creado en create_app).
    notifier = Notifier(recipients=app.state.recipients, settings=settings)
    dispatcher.subscribe(notifier.on_event)

    # Git agnóstico (opcional)
    git_provider = build_git_provider(settings)

    processor = IntentProcessor(
        state_store=state_store,
        sandbox=sandbox,
        classifier=classifier,
        resolver=resolver,
        dispatcher=dispatcher,
        audit=audit,
        git_provider=git_provider,
        cost_ledger=cost_ledger,
        policy=policy,
        merger=merger,
        verifier=verifier,
        project_registry=app.state.projects,
        replication=replication,
        history=history,
        approvals=app.state.approvals,
        connections=app.state.connections,
        rate_limit_per_min=settings.intent_rate_limit_per_min,
    )

    # Publicar en app.state para deps / ws / dashboard
    app.state.state_store = state_store
    app.state.router = router
    app.state.dispatcher = dispatcher
    app.state.webhook_sender = webhook_sender
    app.state.audit = audit
    app.state.processor = processor
    app.state.cost_ledger = cost_ledger
    app.state.memory = team_memory
    app.state.replication = replication
    app.state.history = history
    app.state.context_graph = context_graph
    app.state.notifier = notifier

    # Persistencia: recarga el estado guardado y lo vuelca periódicamente +
    # al apagar (sobrevive reinicios/redeploys). Vacío = todo en memoria.
    persister = None
    if settings.state_dir:
        persister = StatePersister(settings.state_dir, {
            "projects": app.state.projects, "invites": app.state.invites,
            "recipients": app.state.recipients, "approvals": app.state.approvals,
            "tasks": app.state.tasks, "reviews": app.state.reviews, "state": state_store})
        persister.load_all()
        persister.start(settings.persist_interval_seconds)
    app.state.persister = persister

    try:
        yield
    finally:
        if persister is not None:
            await persister.stop()
        await dispatcher.stop()
        await webhook_sender.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.assert_production_ready()  # fail-fast con secretos inseguros en prod
    for _warn in settings.runtime_warnings():  # avisos no fatales (riesgo/ToS)
        print(f"[VibeSync] ⚠  {_warn}")
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        summary="Headless Cloud IDE + Agentic VCS, auto-alojable.",
        description=ATTRIBUTION_NOTICE,
        lifespan=lifespan,
    )

    # Singletons disponibles ya en la construcción (los necesita el middleware).
    jwt_manager = JWTManager(settings)
    app.state.settings = settings
    app.state.jwt_manager = jwt_manager
    app.state.connections = ws_module_connection_manager()
    app.state.projects = ProjectRegistry()
    app.state.invites = InviteStore()
    app.state.reviews = ReviewStore()
    app.state.recipients = RecipientStore()
    app.state.approvals = ApprovalStore()
    app.state.tasks = TaskStore()
    app.state.pending = PendingSyncStore()
    app.state.git_locks = {}  # project_id -> asyncio.Lock (serializa ops de git)

    # Middleware Zero-Trust (rutas públicas exentas internamente).
    app.add_middleware(JWTAuthMiddleware, jwt_manager=jwt_manager)
    # CORS al exterior del stack (maneja preflight antes que la auth).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.effective_cors_origins(),  # ``*`` local; restringido si expuesto
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers HTTP + WebSocket.
    app.include_router(health.router)
    app.include_router(source.router)
    app.include_router(auth.router)
    app.include_router(intents.router)
    app.include_router(projects.router)
    app.include_router(sync.router)
    app.include_router(metrics.router)
    app.include_router(memory.router)
    app.include_router(history.router)
    app.include_router(replica.router)
    app.include_router(share.router)
    app.include_router(context.router)
    app.include_router(reviews.router)
    app.include_router(graph.router)
    app.include_router(integrations.router)
    app.include_router(remote.router)
    app.include_router(webhooks.router)
    app.include_router(dashboard.router)
    app.include_router(ws_module.router)
    return app


def ws_module_connection_manager():
    """Crea el gestor de conexiones (función aparte para claridad de import)."""
    from vibesync.sync.connection_manager import ConnectionManager

    return ConnectionManager()


app = create_app()


def run() -> None:
    """Entrypoint del script ``vibesync`` (uvicorn programático)."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "vibesync.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.environment == "dev",
    )


if __name__ == "__main__":
    run()
