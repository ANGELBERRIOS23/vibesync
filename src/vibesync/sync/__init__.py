"""Sincronización en tiempo real (WebSocket): protocolo y gestor de conexiones."""
from vibesync.sync.connection_manager import ConnectionManager
from vibesync.sync.protocol import (
    ClientMessage,
    ServerMessage,
    parse_client_message,
)

__all__ = ["ConnectionManager", "ClientMessage", "ServerMessage", "parse_client_message"]
