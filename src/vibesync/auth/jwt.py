"""Emisión y validación de JWTs (Host y Guests efímeros).

Modelo Zero-Trust:
  * El Host posee un token de larga(-ish) vida y un *bootstrap token* fuera de
    banda que lo habilita a emitir invitados.
  * Los Guests reciben JWTs de muy corta vida (minutos), atados a una sesión y
    con el `sub` del Host que los emitió (trazabilidad de la cadena de custodia).
"""
from __future__ import annotations

import time
import uuid

import jwt

from vibesync.config import Settings
from vibesync.models.schemas import Principal


class InvalidTokenError(Exception):
    """El token está ausente, malformado, expirado o con firma inválida."""


class TokenBundle:
    """Resultado de emitir un token: el JWT + metadatos útiles para el cliente."""

    def __init__(self, token: str, principal: Principal, expires_at: int) -> None:
        self.token = token
        self.principal = principal
        self.expires_at = expires_at

    def to_dict(self) -> dict:
        return {
            "token": self.token,
            "token_type": "Bearer",
            "expires_at": self.expires_at,
            "subject": self.principal.subject,
            "role": self.principal.role,
            "session_id": self.principal.session_id,
        }


class JWTManager:
    """Codifica y decodifica JWTs HS256 (o el algoritmo configurado)."""

    def __init__(self, settings: Settings) -> None:
        self._secret = settings.jwt_secret
        self._alg = settings.jwt_algorithm
        self._host_ttl = settings.host_token_ttl_seconds
        self._guest_ttl = settings.guest_token_ttl_seconds
        self._issuer = settings.app_name

    # ── Emisión ───────────────────────────────────────────────────────────────
    def issue_host_token(
        self, subject: str, session_id: str, project_id: str | None = None
    ) -> TokenBundle:
        return self._issue(
            subject=subject, role="host", session_id=session_id, ttl=self._host_ttl,
            project_id=project_id,
        )

    def issue_guest_token(
        self,
        *,
        session_id: str,
        issued_by: str,
        agent_kind: str | None = None,
        subject: str | None = None,
        project_id: str | None = None,
    ) -> TokenBundle:
        """Emite un JWT efímero de invitado, atado a un Host emisor."""
        return self._issue(
            subject=subject or f"guest:{uuid.uuid4().hex[:12]}",
            role="guest",
            session_id=session_id,
            ttl=self._guest_ttl,
            agent_kind=agent_kind,
            issued_by=issued_by,
            project_id=project_id,
        )

    def _issue(
        self,
        *,
        subject: str,
        role: str,
        session_id: str,
        ttl: int,
        agent_kind: str | None = None,
        issued_by: str | None = None,
        project_id: str | None = None,
    ) -> TokenBundle:
        now = int(time.time())
        exp = now + ttl
        claims = {
            "sub": subject,
            "role": role,
            "sid": session_id,
            "iss": self._issuer,
            "iat": now,
            "nbf": now,
            "exp": exp,
            "jti": uuid.uuid4().hex,
        }
        if agent_kind:
            claims["akind"] = agent_kind
        if issued_by:
            claims["iby"] = issued_by
        if project_id:
            claims["pid"] = project_id
        token = jwt.encode(claims, self._secret, algorithm=self._alg)
        principal = Principal(
            subject=subject,
            role=role,
            session_id=session_id,
            agent_kind=agent_kind,
            issued_by=issued_by,
            project_id=project_id,
        )
        return TokenBundle(token=token, principal=principal, expires_at=exp)

    # ── Validación ──────────────────────────────────────────────────────────
    def decode(self, token: str) -> Principal:
        """Valida firma + expiración y devuelve el ``Principal`` o lanza error."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[self._alg],
                options={"require": ["exp", "sub", "sid"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise InvalidTokenError("token expirado") from exc
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(f"token inválido: {exc}") from exc

        return Principal(
            subject=claims["sub"],
            role=claims.get("role", "guest"),
            session_id=claims["sid"],
            agent_kind=claims.get("akind"),
            issued_by=claims.get("iby"),
            project_id=claims.get("pid"),
        )
