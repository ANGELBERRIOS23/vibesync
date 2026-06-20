"""
GitLab Orbit client — consulta el knowledge-graph del codebase
("Software lifecycle context graph for AI agents in GitLab").

Orbit expone el grafo de 3 formas (doc: https://gitlab.com/gitlab-org/orbit/knowledge-graph):
  - Orbit Local  : CLI `orbit` sobre una BD DuckDB local. Traversals = JOINs SQL.
                     orbit index .
                     orbit sql 'SELECT count(*) FROM gl_definition'
  - Orbit Remote : `glab orbit remote query` (traversals JSON, con auth GitLab por query).
  - MCP          : servidor MCP que expone el grafo a agentes (Claude, Cursor, Codex).
                   ← VibeSync es MCP-native, así que en producción este es el camino natural.

Instalar Orbit Local:
  curl -fsSL https://gitlab.com/gitlab-org/orbit/knowledge-graph/-/raw/main/install.sh | bash

NOTA(schema): los nombres exactos de tablas/columnas del grafo se confirman en vivo con
`OrbitLocalTransport().tables()` / `.describe("gl_definition")`. La doc confirma la tabla
`gl_definition` y que Orbit indexa "directories, files, function/class definitions, and
cross-file import references". Las consultas de abajo usan eso; ajustar columnas al schema real.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class CodeUnit:
    """Un nodo del grafo de Orbit (archivo / definición), con sus dependencias."""
    path: str
    kind: str = "file"
    depends_on: list[str] = field(default_factory=list)
    owners: list[str] = field(default_factory=list)
    summary: str = ""


def _run(cmd: list[str], stdin: Optional[str] = None, timeout: int = 120) -> str:
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"`{' '.join(cmd[:2])}` falló: {p.stderr.strip()[:300]}")
    return p.stdout


class OrbitLocalTransport:
    """Orbit Local: grafo en DuckDB, consultado con `orbit sql`."""

    def __init__(self, binary: str = "orbit"):
        self.binary = binary

    def index(self, path: str = ".") -> None:
        """Construye/actualiza el grafo local del repo."""
        _run([self.binary, "index", path], timeout=900)

    def sql(self, query: str) -> list[dict]:
        """Ejecuta SQL DuckDB sobre el grafo local. Devuelve filas como dicts."""
        # `orbit sql` es la interfaz real; intentamos salida JSON y caemos a texto crudo.
        try:
            out = _run([self.binary, "sql", "--format", "json", query])
            data = json.loads(out or "[]")
            return data if isinstance(data, list) else [data]
        except (RuntimeError, json.JSONDecodeError):
            out = _run([self.binary, "sql", query])
            return [{"_raw": out}]

    def tables(self) -> list[str]:
        rows = self.sql("SELECT table_name FROM information_schema.tables")
        return [r.get("table_name", "") for r in rows if "table_name" in r]

    def describe(self, table: str) -> list[dict]:
        return self.sql(f"DESCRIBE {table}")


class OrbitRemoteTransport:
    """Orbit Remote: SDLC + código vía `glab orbit remote query` (auth GitLab por query)."""

    def __init__(self, glab: str = "glab"):
        self.glab = glab

    def schema(self) -> str:
        return _run([self.glab, "orbit", "remote", "schema"])

    def query(self, query: dict) -> Any:
        """Ejecuta un traversal JSON. Ej:
        {"query":{"query_type":"traversal","node":{"id":"p","entity":"Project",
         "filters":{"full_path":{"op":"starts_with","value":"grupo/"}}},"limit":5}}
        """
        out = _run([self.glab, "orbit", "remote", "query", "-"], stdin=json.dumps(query))
        return json.loads(out or "null")


class OrbitClient:
    """Cliente de alto nivel. Por defecto Orbit Local (DuckDB)."""

    def __init__(self, local: Optional[OrbitLocalTransport] = None,
                 remote: Optional[OrbitRemoteTransport] = None):
        self.local = local or OrbitLocalTransport()
        self.remote = remote

    def units_for_paths(self, paths: list[str]) -> list[CodeUnit]:
        """
        Dado un conjunto de archivos (que el agente Duo identificó para la tarea),
        trae sus definiciones + referencias de import (dependencias) desde el grafo.
        """
        if not paths:
            return []
        in_list = ",".join("'" + p.replace("'", "''") + "'" for p in paths)
        by_path: dict[str, CodeUnit] = {p: CodeUnit(path=p) for p in paths}

        # Definiciones por archivo (tabla confirmada en la doc: gl_definition).
        try:
            for r in self.local.sql(
                f"SELECT path, name FROM gl_definition WHERE path IN ({in_list})"
            ):
                p = r.get("path")
                if p:
                    u = by_path.setdefault(p, CodeUnit(path=p))
                    if r.get("name"):
                        u.summary = (u.summary + ", " + r["name"]).strip(", ")
        except RuntimeError:
            pass  # columnas con otro nombre; confirmar con .describe('gl_definition')

        # Dependencias: referencias de import cruzadas. TODO(schema): confirmar el nombre
        # real de la tabla/columnas de imports con `.tables()`.
        try:
            for r in self.local.sql(
                "SELECT source_path, target_path FROM gl_import_reference "
                f"WHERE source_path IN ({in_list})"
            ):
                src, tgt = r.get("source_path"), r.get("target_path")
                if src and tgt:
                    by_path.setdefault(src, CodeUnit(path=src)).depends_on.append(tgt)
        except RuntimeError:
            pass  # el plan funciona igual; solo no enriquece dependencias

        return list(by_path.values())
