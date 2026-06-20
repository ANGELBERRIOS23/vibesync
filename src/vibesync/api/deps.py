"""Dependencias FastAPI: exponen los singletons guardados en ``app.state``.

Los componentes se construyen una sola vez en el ``lifespan`` (ver ``main.py``)
y se inyectan aquí, evitando estado global y facilitando el testeo.
"""
from __future__ import annotations

from fastapi import Request

from vibesync.auth.jwt import JWTManager
from vibesync.config import Settings
from vibesync.mcp.server import IntentProcessor
from vibesync.security.audit import AuditLog
from vibesync.sync.connection_manager import ConnectionManager

# Reexport para comodidad en routers.
from vibesync.auth.middleware import get_principal  # noqa: F401


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_jwt_manager(request: Request) -> JWTManager:
    return request.app.state.jwt_manager


def get_processor(request: Request) -> IntentProcessor:
    return request.app.state.processor


def get_audit(request: Request) -> AuditLog:
    return request.app.state.audit


def get_connection_manager(request: Request) -> ConnectionManager:
    return request.app.state.connections
