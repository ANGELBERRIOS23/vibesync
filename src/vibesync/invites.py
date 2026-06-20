"""Invitaciones tipo "share link" (estilo Live Share).

Un miembro genera un código de invitación para su proyecto; quien recibe el link
lo canjea (sin tener nada configurado) y obtiene todo lo necesario para unirse:
URL del host, proyecto, repo a clonar y un token de invitado efímero.

El código ES la credencial (capability): aleatorio, con expiración y usos
limitados. El canje mintea un JWT de invitado con scope al proyecto.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass, field


@dataclass
class Invite:
    code: str
    project_id: str
    host_url: str
    repo_remote: str | None
    trunk: str
    created_by: str
    expires_at: float
    push_mode: str = "cloud"
    max_uses: int = 20
    uses: int = 0

    def valid(self, now: float | None = None) -> bool:
        now = now if now is not None else time.time()
        return now < self.expires_at and (self.max_uses <= 0 or self.uses < self.max_uses)


@dataclass
class InviteStore:
    _invites: dict[str, Invite] = field(default_factory=dict)

    def create(self, *, project_id: str, host_url: str, repo_remote: str | None,
               trunk: str, created_by: str, push_mode: str = "cloud",
               ttl: int = 86400, max_uses: int = 20) -> Invite:
        code = secrets.token_urlsafe(12)
        inv = Invite(code=code, project_id=project_id, host_url=host_url.rstrip("/"),
                     repo_remote=repo_remote, trunk=trunk, created_by=created_by,
                     push_mode=push_mode, expires_at=time.time() + ttl, max_uses=max_uses)
        self._invites[code] = inv
        return inv

    def get(self, code: str) -> Invite | None:
        return self._invites.get(code)

    def consume(self, code: str) -> Invite | None:
        """Valida y cuenta un uso. Devuelve el invite si es válido, si no None."""
        inv = self._invites.get(code)
        if inv is None or not inv.valid():
            return None
        inv.uses += 1
        return inv

    def revoke(self, code: str) -> None:
        self._invites.pop(code, None)

    def snapshot(self) -> dict:
        return {c: asdict(i) for c, i in self._invites.items()}

    def restore(self, data: dict) -> None:
        self._invites = {c: Invite(**d) for c, d in (data or {}).items()}
