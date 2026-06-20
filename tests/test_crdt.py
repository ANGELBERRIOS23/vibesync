"""Pruebas del CRDT LWW-Map: convergencia, idempotencia, tombstones."""
from vibesync.crdt.lww_map import LWWMap
from vibesync.crdt.replication import ReplicationManager


def test_convergencia_independiente_del_orden():
    a, b = LWWMap("A"), LWWMap("B")
    a.set("x", "a1"); a.set("z", "a-z")
    b.set("y", "b1"); b.set("z", "b-z")          # conflicto en z
    ax, bx = a.to_dict(), b.to_dict()
    a2 = LWWMap.from_dict(ax); a2.merge(LWWMap.from_dict(bx))
    b2 = LWWMap.from_dict(bx); b2.merge(LWWMap.from_dict(ax))
    assert a2.items() == b2.items()              # convergen al mismo estado
    assert set(a2.items()) == {"x", "y", "z"}


def test_idempotente():
    a = LWWMap("A"); a.set("x", "1")
    b = LWWMap.from_dict(a.to_dict())
    before = a.items()
    a.merge(b); a.merge(b)                        # repetir no cambia nada
    assert a.items() == before


def test_tombstone_posterior_gana():
    a = LWWMap("A"); a.set("x", "1")
    b = LWWMap.from_dict(a.to_dict())
    b.delete("x")                                # borrado posterior (lamport mayor)
    a.merge(b)
    assert a.get("x") is None and "x" not in a.items()


def test_replication_manager_converge():
    r1, r2 = ReplicationManager("n1"), ReplicationManager("n2")
    r1.record("repo", "a.py", "h1")
    r2.record("repo", "b.py", "h2")
    s1 = r1.merge("repo", r2.export("repo"))
    s2 = r2.merge("repo", r1.export("repo"))
    assert s1 == s2 == {"a.py": "h1", "b.py": "h2"}
