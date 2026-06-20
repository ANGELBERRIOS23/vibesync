"""Núcleo: árbol de estado autoritativo y excepciones del dominio."""
from vibesync.core.exceptions import (
    LockConflictError,
    SandboxViolationError,
    StaleStateError,
    VibeSyncError,
)
from vibesync.core.state_store import StateStore
from vibesync.core.state_tree import StateNode, StateSnapshot, StateTree

__all__ = [
    "StateTree",
    "StateStore",
    "StateNode",
    "StateSnapshot",
    "VibeSyncError",
    "StaleStateError",
    "LockConflictError",
    "SandboxViolationError",
]
