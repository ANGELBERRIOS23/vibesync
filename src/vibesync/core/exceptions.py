"""Excepciones del dominio de VibeSync."""
from __future__ import annotations


class VibeSyncError(Exception):
    """Raíz de todos los errores controlados del framework."""


class StaleStateError(VibeSyncError):
    """El agente planificó sobre una versión del árbol que ya no es vigente."""

    def __init__(self, path: str, base_hash: str | None, current_hash: str | None) -> None:
        self.path = path
        self.base_hash = base_hash
        self.current_hash = current_hash
        super().__init__(
            f"Estado obsoleto en '{path}': base={base_hash!r} vigente={current_hash!r}"
        )


class LockConflictError(VibeSyncError):
    """Una ruta requerida está bloqueada por otro principal."""

    def __init__(self, path: str, locked_by: str) -> None:
        self.path = path
        self.locked_by = locked_by
        super().__init__(f"Ruta '{path}' bloqueada por '{locked_by}'.")


class SandboxViolationError(VibeSyncError):
    """El código propuesto violó las reglas del sandbox de AST."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("Violación de sandbox: " + "; ".join(violations))
