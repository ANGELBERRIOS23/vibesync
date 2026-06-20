"""Middleware de autenticación JWT para rutas HTTP.

Adjunta ``request.state.principal`` cuando el Bearer token es válido. Las rutas
públicas (health, source, emisión de token de Host) quedan exentas. El WebSocket
se autentica aparte en el handshake (ver ``api/ws.py``).
"""
from __future__ import annotations

from collections.abc import Iterable

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from vibesync.auth.jwt import InvalidTokenError, JWTManager
from vibesync.models.schemas import Principal

# Prefijos exentos de autenticación (rutas públicas o auto-autenticadas).
DEFAULT_PUBLIC_PATHS: tuple[str, ...] = (
    "/health",
    "/source",          # AGPLv3 §13: el código debe ser accesible
    "/docs",
    "/openapi.json",
    "/redoc",
    "/auth/host",       # bootstrap del Host (valida su propio token aparte)
    "/webhooks",        # lo llaman GitHub/GitLab/Gitea (verifican firma HMAC)
    "/join",            # share links: la persona invitada aún no tiene token
)

# Rutas públicas por coincidencia EXACTA (no prefijo) — p. ej. el HTML del
# dashboard, que se autentica del lado del cliente con un token; y los webhooks
# entrantes de mensajería, que se autentican con su propio secreto (Telegram) o
# token de verificación + rol admin (WhatsApp), no con Bearer.
PUBLIC_EXACT: frozenset[str] = frozenset({
    "/", "/dashboard",
    "/integrations/telegram/webhook",
    "/integrations/whatsapp/webhook",
})


class JWTAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, jwt_manager: JWTManager, public_paths: Iterable[str] | None = None):
        super().__init__(app)
        self._jwt = jwt_manager
        self._public = tuple(public_paths) if public_paths else DEFAULT_PUBLIC_PATHS

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if (request.method == "OPTIONS" or path in PUBLIC_EXACT
                or any(path.startswith(p) for p in self._public)):
            return await call_next(request)

        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return JSONResponse(
                {"detail": "Falta el header Authorization: Bearer <token>."},
                status_code=401,
            )
        token = auth[len("Bearer ") :].strip()
        try:
            principal = self._jwt.decode(token)
        except InvalidTokenError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=401)

        request.state.principal = principal
        return await call_next(request)


def get_principal(request: Request) -> Principal:
    """Dependencia FastAPI: recupera el ``Principal`` adjuntado por el middleware."""
    principal = getattr(request.state, "principal", None)
    if principal is None:  # pragma: no cover - defensa en profundidad
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="No autenticado.")
    return principal
