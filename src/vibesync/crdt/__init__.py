"""CRDTs para estado replicado multi-réplica (escala horizontal + offline)."""
from vibesync.crdt.lww_map import LWWMap
from vibesync.crdt.replication import ReplicationManager

__all__ = ["LWWMap", "ReplicationManager"]
