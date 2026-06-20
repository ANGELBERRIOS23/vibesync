"""Sandbox de análisis estático (AST) para el código propuesto por los agentes.

Antes de integrar código al árbol central, se PARSEA (nunca se ejecuta) y se
recorre su AST para:
  1. Rechazar código sintácticamente inválido.
  2. Detectar llamadas peligrosas (eval/exec/compile, os.system, subprocess…).
  3. Bloquear la INYECCIÓN DE DEPENDENCIAS NO AUTORIZADAS: cualquier import de
     un módulo de nivel superior que no esté en la allowlist (stdlib + deps
     declaradas del proyecto) se marca como violación.

Esto es defensa estática: complementa, no sustituye, al aislamiento en runtime
(contenedores, seccomp, etc.).
"""
from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field

# Funciones built-in peligrosas (ejecución dinámica / introspección sensible).
_DANGEROUS_CALLS: frozenset[str] = frozenset(
    {"eval", "exec", "compile", "__import__", "globals", "locals", "vars",
     "getattr", "setattr", "delattr", "open"}
)

# Módulos cuyo uso se considera de alto riesgo dentro de código propuesto.
_DANGEROUS_MODULES: frozenset[str] = frozenset(
    {"os", "sys", "subprocess", "socket", "shutil", "ctypes", "pickle",
     "marshal", "importlib", "pty", "multiprocessing", "signal", "resource"}
)

# Atributos peligrosos accedidos sobre cualquier objeto (p. ej. os.system).
_DANGEROUS_ATTRS: frozenset[str] = frozenset(
    {"system", "popen", "spawn", "spawnl", "spawnv", "fork", "execv", "execve",
     "remove", "rmtree", "unlink", "kill", "load", "loads"}
)


@dataclass
class SandboxVerdict:
    """Veredicto del análisis de un archivo de código."""

    safe: bool
    violations: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    unauthorized_dependencies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "safe": self.safe,
            "violations": self.violations,
            "imports": self.imports,
            "unauthorized_dependencies": self.unauthorized_dependencies,
        }


class ASTSandbox:
    """Analizador estático que produce un :class:`SandboxVerdict`."""

    def __init__(self, allowed_dependencies: list[str] | None = None) -> None:
        # Allowlist de imports de terceros = stdlib + dependencias declaradas.
        self._allowed = set(allowed_dependencies or []) | _stdlib_modules()

    def inspect(self, source: str, *, filename: str = "<proposed>") -> SandboxVerdict:
        """Parsea y analiza ``source``. Nunca ejecuta el código."""
        try:
            tree = ast.parse(source, filename=filename)
        except SyntaxError as exc:
            return SandboxVerdict(
                safe=False,
                violations=[f"Sintaxis inválida en {filename}: {exc.msg} (línea {exc.lineno})"],
            )

        violations: list[str] = []
        imports: list[str] = []
        unauthorized: list[str] = []

        for node in ast.walk(tree):
            # ── Imports ──────────────────────────────────────────────────────
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    imports.append(alias.name)
                    self._check_import(top, alias.name, violations, unauthorized)
            elif isinstance(node, ast.ImportFrom):
                # Ignora imports relativos (mismo proyecto); módulo None ⇒ relativo.
                if node.level and not node.module:
                    continue
                top = (node.module or "").split(".")[0]
                if top:
                    imports.append(node.module or "")
                    self._check_import(top, node.module or "", violations, unauthorized)

            # ── Llamadas peligrosas ───────────────────────────────────────────
            elif isinstance(node, ast.Call):
                self._check_call(node, violations)

            # ── Acceso a atributos peligrosos ────────────────────────────────
            elif isinstance(node, ast.Attribute):
                if node.attr in _DANGEROUS_ATTRS:
                    violations.append(f"Acceso a atributo peligroso: .{node.attr}")

            # ── Dunder sospechosos (escape de sandbox) ────────────────────────
            elif isinstance(node, ast.Name):
                if node.id in {"__builtins__", "__subclasses__", "__globals__"}:
                    violations.append(f"Uso de identificador sensible: {node.id}")

        return SandboxVerdict(
            safe=not violations,
            violations=violations,
            imports=sorted(set(imports)),
            unauthorized_dependencies=sorted(set(unauthorized)),
        )

    # ── Internos ───────────────────────────────────────────────────────────────
    def _check_import(
        self, top: str, full: str, violations: list[str], unauthorized: list[str]
    ) -> None:
        if top in _DANGEROUS_MODULES:
            violations.append(f"Import de módulo peligroso: {full}")
        elif top not in self._allowed:
            unauthorized.append(top)
            violations.append(f"Dependencia no autorizada: {full} (top-level '{top}')")

    def _check_call(self, node: ast.Call, violations: list[str]) -> None:
        func = node.func
        if isinstance(func, ast.Name) and func.id in _DANGEROUS_CALLS:
            violations.append(f"Llamada peligrosa: {func.id}()")
        elif isinstance(func, ast.Attribute) and func.attr in _DANGEROUS_ATTRS:
            violations.append(f"Llamada a método peligroso: .{func.attr}()")


def _stdlib_modules() -> set[str]:
    """Conjunto de módulos de la stdlib disponibles (best-effort por versión)."""
    names = getattr(sys, "stdlib_module_names", None)
    if names:
        return set(names)
    # Fallback mínimo para entornos sin `stdlib_module_names` (< 3.10).
    return {
        "abc", "asyncio", "base64", "collections", "contextlib", "dataclasses",
        "datetime", "enum", "functools", "hashlib", "io", "itertools", "json",
        "math", "re", "string", "time", "typing", "uuid",
    }
