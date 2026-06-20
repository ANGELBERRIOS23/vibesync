"""Persistencia: el estado sobrevive reinicios (snapshot/restore + e2e)."""
import asyncio

from fastapi.testclient import TestClient

from vibesync.config import get_settings
from vibesync.core.persistence import StatePersister
from vibesync.core.state_store import StateStore
from vibesync.invites import InviteStore
from vibesync.main import create_app
from vibesync.models.schemas import ChangeOp, FileChange
from vibesync.notify.recipients import RecipientStore
from vibesync.projects import Project, ProjectRegistry
from vibesync.remote.approvals import ApprovalStore
from vibesync.remote.tasks import TaskStore
from vibesync.reviews import ReviewStore


def test_roundtrip_de_todos_los_stores(tmp_path):
    # Stores "antes" poblados.
    projects = ProjectRegistry(); projects.register(Project(project_id="p", name="P", remote="r", push_mode="host"))
    invites = InviteStore(); inv = invites.create(project_id="p", host_url="http://h", repo_remote=None,
                                                  trunk="main", created_by="a")
    recips = RecipientStore(); recips.add(channel="telegram", address="123", role="admin")
    tasks = TaskStore(); t = tasks.create(project_id="p", title="t", instruction="hazlo", created_by="a")
    approvals = ApprovalStore(); ap = approvals.create(project_id="p", intent_id="i", requested_by="a",
                                                       paths=["x.py"], reasons=["secreto"], changes=[{"path": "x.py", "op": "create"}])
    reviews = ReviewStore(); reviews.add(project_id="p", author="a", kind="security", severity="high", title="bug")
    state = StateStore()
    asyncio.run(state.get("p").apply([FileChange(path="a.py", op=ChangeOp.CREATE, proposed_content="x=1\n")], "a"))

    stores = {"projects": projects, "invites": invites, "recipients": recips,
              "tasks": tasks, "approvals": approvals, "reviews": reviews, "state": state}
    StatePersister(tmp_path, stores).save_all()

    # Stores "después" (frescos) restauran desde disco.
    p2 = ProjectRegistry(); i2 = InviteStore(); r2 = RecipientStore(); t2 = TaskStore()
    a2 = ApprovalStore(); rv2 = ReviewStore(); s2 = StateStore()
    StatePersister(tmp_path, {"projects": p2, "invites": i2, "recipients": r2, "tasks": t2,
                              "approvals": a2, "reviews": rv2, "state": s2}).load_all()

    assert p2.get("p").push_mode == "host"
    assert i2.get(inv.code) is not None and i2.get(inv.code).project_id == "p"
    assert r2.is_admin("telegram", "123")
    assert t2.get(t.task_id).instruction == "hazlo" and t2.list(project_id="p")
    assert a2.get(ap.approval_id).reasons == ["secreto"] and a2.list(project_id="p", status="pending")
    assert r2 and rv2.list("p")[0].title == "bug"
    assert s2.versions().get("p") == 1 and "a.py" in s2.get("p").paths()


def _host(c):
    return c.post("/auth/host", json={"subject": "h", "session_id": "s", "project_id": "demo",
                  "bootstrap_token": "change-me-bootstrap"}).json()["token"]


def test_estado_sobrevive_reinicio_e2e(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_STATE_DIR", str(tmp_path / "state"))
    get_settings.cache_clear()
    try:
        # App "1": registra proyecto + genera link; al cerrar, persiste (stop()→save_all).
        code = None
        with TestClient(create_app()) as c1:
            H = {"authorization": f"Bearer {_host(c1)}"}
            c1.post("/projects", headers=H, json={"project_id": "demo", "name": "demo",
                    "remote": "https://example.com/r", "trunk": "main", "push_mode": "host"})
            code = c1.post("/share", headers=H).json()["code"]

        # App "2": arranque nuevo (otro proceso simulado) carga el estado guardado.
        with TestClient(create_app()) as c2:
            H = {"authorization": f"Bearer {_host(c2)}"}
            projs = c2.get("/projects", headers=H).json()["projects"]
            assert any(p["project_id"] == "demo" for p in projs)        # proyecto sobrevivió
            assert c2.get(f"/join/{code}").status_code == 200            # el link sigue vivo
    finally:
        get_settings.cache_clear()
