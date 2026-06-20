"""Pruebas de time-travel: reconstrucción de estado, changeset de revert y undo."""
import asyncio

from vibesync.conflict.classifier import ConflictClassifier
from vibesync.conflict.resolver import ConflictResolver
from vibesync.config import Settings
from vibesync.core.state_store import StateStore
from vibesync.events.dispatcher import EventDispatcher
from vibesync.history import HistoryStore
from vibesync.mcp.server import IntentProcessor
from vibesync.models.schemas import ChangeOp, FileChange, Intent, IntentKind, Principal
from vibesync.routing.llm_router import LLMRouter
from vibesync.security.ast_sandbox import ASTSandbox
from vibesync.security.audit import AuditLog


def test_state_at_y_revert_changeset(tmp_path):
    h = HistoryStore(path=str(tmp_path / "h.jsonl"))
    h.record(project_id="p", version=1, actor="a", message="m1", files={"f.py": "A", "g.py": "G"})
    h.record(project_id="p", version=2, actor="a", message="m2", files={"f.py": "B"})
    h.record(project_id="p", version=3, actor="a", message="m3", files={"g.py": None})  # borra g
    assert h.state_at("p", 1) == {"f.py": "A", "g.py": "G"}
    assert h.state_at("p", 3) == {"f.py": "B"}
    ops = {c.path: c.op.value for c in h.revert_changeset("p", 1)}
    assert ops == {"f.py": "update", "g.py": "create"}


def _proc(tmp_path):
    settings = Settings(_env_file=None)
    store = StateStore()
    hist = HistoryStore(path=str(tmp_path / "h.jsonl"))
    proc = IntentProcessor(
        state_store=store, sandbox=ASTSandbox(settings.allowed_dependencies),
        classifier=ConflictClassifier(),
        resolver=ConflictResolver(LLMRouter.from_settings(settings)),
        dispatcher=EventDispatcher(webhook_sender=None, environment="test"),
        audit=AuditLog(path=str(tmp_path / "a.jsonl")), history=hist)
    return proc, store, hist


def test_undo_restaura_contenido_previo(tmp_path):
    async def scenario():
        proc, store, hist = _proc(tmp_path)
        p = Principal(subject="dev", role="guest", session_id="s", project_id="proj")
        h0 = StateStore  # noqa: F841
        await proc.process(Intent(intent_id="c1", kind=IntentKind.COMMIT, session_id="s",
            changes=[FileChange(path="m.py", op=ChangeOp.CREATE, proposed_content="V = 1\n")]), p)
        base_hash = store.get("proj")._nodes["m.py"].content_hash  # noqa: SLF001
        await proc.process(Intent(intent_id="c2", kind=IntentKind.COMMIT, session_id="s",
            changes=[FileChange(path="m.py", op=ChangeOp.UPDATE, base_hash=base_hash,
                                proposed_content="V = 2\n")]), p)
        assert store.get("proj").version == 2

        # Revert a v1 → un commit de reversión que restaura "V = 1".
        changes = hist.revert_changeset("proj", 1)
        r = await proc.process(Intent(intent_id="rev", kind=IntentKind.COMMIT, session_id="s",
                                      changes=changes), p)
        assert r.status == "committed"
        from vibesync.core.state_tree import StateTree
        assert store.get("proj")._nodes["m.py"].content_hash == StateTree.hash_content("V = 1\n")  # noqa: SLF001

    asyncio.run(scenario())
