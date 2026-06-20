"""Aprobaciones humanas retenidas (Human-in-the-Loop).

Cuando un COMMIT toca rutas protegidas o trae un posible secreto, NO se consolida:
se crea una :class:`ApprovalRequest` que retiene los cambios y se avisa al admin
(con botones aprobar/rechazar en el chat). Es el equivalente self-hosted al
diff-con-approve/reject del remote control de Claude — pero desde WhatsApp/Telegram.
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field


@dataclass
class ApprovalRequest:
    approval_id: str
    project_id: str
    intent_id: str
    requested_by: str
    paths: list[str]
    reasons: list[str]
    changes: list[dict] = field(default_factory=list)   # FileChange serializados
    status: str = "pending"                              # pending | approved | rejected
    decided_by: str = ""
    at: float = 0.0
    decided_at: float = 0.0

    def to_dict(self, *, with_changes: bool = False) -> dict:
        d = asdict(self)
        if not with_changes:
            d["changes"] = [{"path": c.get("path"), "op": c.get("op")} for c in self.changes]
        return d


class ApprovalStore:
    def __init__(self) -> None:
        self._items: dict[str, ApprovalRequest] = {}
        self._by_project: dict[str, list[str]] = defaultdict(list)

    def create(self, *, project_id: str, intent_id: str, requested_by: str,
               paths: list[str], reasons: list[str], changes: list[dict]) -> ApprovalRequest:
        ap = ApprovalRequest(
            approval_id=uuid.uuid4().hex[:12], project_id=project_id, intent_id=intent_id,
            requested_by=requested_by, paths=list(paths), reasons=list(reasons),
            changes=changes, at=time.time())
        self._items[ap.approval_id] = ap
        self._by_project[project_id].append(ap.approval_id)
        return ap

    def get(self, approval_id: str) -> ApprovalRequest | None:
        return self._items.get(approval_id)

    def list(self, *, project_id: str | None = None, status: str | None = None,
             limit: int = 50) -> list[ApprovalRequest]:
        ids = self._by_project.get(project_id, []) if project_id else list(self._items)
        out = [self._items[i] for i in ids if i in self._items]
        if status:
            out = [a for a in out if a.status == status]
        return sorted(out, key=lambda a: a.at)[-limit:]

    def decide(self, approval_id: str, *, approved: bool, by: str) -> ApprovalRequest | None:
        """Marca la decisión. Devuelve la solicitud SOLO si estaba pendiente."""
        ap = self._items.get(approval_id)
        if ap is None or ap.status != "pending":
            return None
        ap.status = "approved" if approved else "rejected"
        ap.decided_by = by
        ap.decided_at = time.time()
        return ap

    def snapshot(self) -> dict:
        return {aid: asdict(a) for aid, a in self._items.items()}

    def restore(self, data: dict) -> None:
        self._items = {}
        self._by_project = defaultdict(list)
        for aid, d in (data or {}).items():
            ap = ApprovalRequest(**d)
            self._items[aid] = ap
            self._by_project[ap.project_id].append(aid)
