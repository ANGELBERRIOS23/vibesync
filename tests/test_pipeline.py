"""Pruebas end-to-end del IntentProcessor (sin red; proveedores simulados).

Se envuelven con ``asyncio.run`` para no depender de un plugin async de pytest;
con ``pytest-asyncio`` instalado (ver dev-deps) también podrían escribirse como
``async def`` gracias a ``asyncio_mode = auto``.
"""
import asyncio

from vibesync.conflict.classifier import ConflictClassifier
from vibesync.conflict.resolver import ConflictResolver
from vibesync.config import Settings
from vibesync.core.state_store import StateStore
from vibesync.events.dispatcher import EventDispatcher
from vibesync.mcp.server import IntentProcessor
from vibesync.models.schemas import ChangeOp, FileChange, Intent, IntentKind, Principal
from vibesync.routing.llm_router import LLMRouter
from vibesync.security.ast_sandbox import ASTSandbox
from vibesync.security.audit import AuditLog


def _build(tmp_path):
    settings = Settings(_env_file=None)
    store = StateStore()
    proc = IntentProcessor(
        state_store=store,
        sandbox=ASTSandbox(settings.allowed_dependencies),
        classifier=ConflictClassifier(),
        resolver=ConflictResolver(LLMRouter.from_settings(settings)),
        dispatcher=EventDispatcher(webhook_sender=None, environment="test"),
        audit=AuditLog(path=str(tmp_path / "audit.jsonl")),
        git_provider=None,
    )
    return proc, store


def _processor(tmp_path):
    proc, store = _build(tmp_path)
    return proc, store.get(None)  # árbol del proyecto por defecto


P = Principal(subject="agent:1", role="guest", session_id="s1", agent_kind="claude-code")


def test_propose_limpio_y_commit(tmp_path):
    async def scenario():
        proc, tree = _processor(tmp_path)
        change = FileChange(path="a.py", op=ChangeOp.CREATE, proposed_content="x = 1\n")

        r1 = await proc.process(
            Intent(intent_id="i1", kind=IntentKind.PROPOSE, session_id="s1", changes=[change]), P
        )
        assert r1.status == "accepted" and not r1.report.has_conflict

        r2 = await proc.process(
            Intent(intent_id="i2", kind=IntentKind.COMMIT, session_id="s1", changes=[change]), P
        )
        assert r2.status == "committed" and tree.version == 1

    asyncio.run(scenario())


def test_sandbox_rechaza_codigo_peligroso(tmp_path):
    async def scenario():
        proc, _ = _processor(tmp_path)
        bad = FileChange(path="evil.py", op=ChangeOp.CREATE,
                         proposed_content="import os\nos.system('x')\n")
        r = await proc.process(
            Intent(intent_id="i3", kind=IntentKind.PROPOSE, session_id="s1", changes=[bad]), P
        )
        assert r.status == "rejected" and r.sandbox_violations

    asyncio.run(scenario())


def test_conflicto_estructural_se_detecta(tmp_path):
    async def scenario():
        proc, tree = _processor(tmp_path)
        base = FileChange(path="m.py", op=ChangeOp.CREATE,
                          proposed_content="def f():\n    return 1\n")
        await proc.process(
            Intent(intent_id="c1", kind=IntentKind.COMMIT, session_id="s1", changes=[base]), P
        )
        # Update con base_hash obsoleto + cambio estructural ⇒ conflicto.
        stale = FileChange(path="m.py", op=ChangeOp.UPDATE, base_hash="viejo",
                           proposed_content="def f():\n    return 2\n\nclass C:\n    pass\n")
        r = await proc.process(
            Intent(intent_id="c2", kind=IntentKind.PROPOSE, session_id="s1", changes=[stale]), P
        )
        assert r.report.has_conflict
        assert r.report.structural_signals
        assert r.status in ("conflict", "escalate")

    asyncio.run(scenario())


def test_multi_repo_arboles_aislados(tmp_path):
    """Dos proyectos → árboles de estado independientes (multi-repo real)."""
    async def scenario():
        proc, store = _build(tmp_path)
        pa = Principal(subject="a", role="guest", session_id="s", project_id="repoA")
        pb = Principal(subject="b", role="guest", session_id="s", project_id="repoB")
        ch = FileChange(path="app.py", op=ChangeOp.CREATE, proposed_content="x = 1\n")

        ra = await proc.process(
            Intent(intent_id="a1", kind=IntentKind.COMMIT, session_id="s", changes=[ch]), pa)
        assert ra.status == "committed" and ra.project_id == "repoA"
        assert store.get("repoA").version == 1
        assert store.get("repoB").version == 0  # otro repo NO se ve afectado

        rb = await proc.process(
            Intent(intent_id="b1", kind=IntentKind.COMMIT, session_id="s", changes=[ch]), pb)
        assert rb.status == "committed" and store.get("repoB").version == 1
        assert store.get("repoA").version == 1  # sigue intacto

    asyncio.run(scenario())
