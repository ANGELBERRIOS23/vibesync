"""Autenticación Zero-Trust: emisión y validación de JWTs efímeros."""
from vibesync.auth.jwt import (
    InvalidTokenError,
    JWTManager,
    TokenBundle,
)
from vibesync.auth.middleware import JWTAuthMiddleware, get_principal

__all__ = [
    "JWTManager",
    "TokenBundle",
    "InvalidTokenError",
    "JWTAuthMiddleware",
    "get_principal",
]
