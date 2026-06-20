"""Grafo de contexto del proyecto (memoria + ahorro de tokens).

Inspirado en los enfoques tipo GraphRAG/"Graphify": en vez de volcarle al agente
archivos enteros, VibeSync mantiene un GRAFO del proyecto —archivos, símbolos
(defs/clases), notas de la memoria de equipo y commits recientes, con sus
relaciones— y entrega un **subgrafo compacto y relevante** para la tarea. Eso
reduce tokens, da continuidad (memoria) y se puede VISUALIZAR en el dashboard.

Se construye on-demand desde el espejo del proyecto + historial + memoria.
"""
from __future__ import annotations

import ast
import os

_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}
_MAX_FILES = 400


def _py_symbols(source: str) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(f"def {node.name}()")
        elif isinstance(node, ast.ClassDef):
            out.append(f"class {node.name}")
    return out


class ContextGraph:
    def __init__(self, *, projects, state_store, history, memory) -> None:
        self._projects = projects
        self._store = state_store
        self._history = history
        self._memory = memory

    # ── Recolección de archivos/símbolos ─────────────────────────────────────
    def _files_and_symbols(self, project_id: str) -> dict[str, list[str]]:
        project = self._projects.get(project_id)
        mirror = project.mirror_path if project else None
        result: dict[str, list[str]] = {}
        if mirror and os.path.isdir(mirror):
            count = 0
            for root, dirs, files in os.walk(mirror):
                dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                for fn in files:
                    if count >= _MAX_FILES:
                        return result
                    rel = os.path.relpath(os.path.join(root, fn), mirror)
                    syms: list[str] = []
                    if fn.endswith(".py"):
                        try:
                            with open(os.path.join(root, fn), encoding="utf-8", errors="ignore") as fh:
                                syms = _py_symbols(fh.read())
                        except OSError:
                            syms = []
                    result[rel] = syms
                    count += 1
        else:                                   # sin espejo: solo rutas del árbol
            for p in self._store.get(project_id).paths():
                result[p] = []
        return result

    # ── Grafo completo (para visualizar) ─────────────────────────────────────
    def build(self, project_id: str) -> dict:
        files = self._files_and_symbols(project_id)
        notes = self._memory.list(project_id, limit=100) if self._memory else []
        commits = self._history.list(project_id, limit=40) if self._history else []

        nodes: list[dict] = []
        edges: list[dict] = []
        for path, syms in files.items():
            nodes.append({"id": f"file:{path}", "type": "file", "label": path,
                          "symbols": len(syms)})
            for s in syms:
                sid = f"sym:{path}:{s}"
                nodes.append({"id": sid, "type": "symbol", "label": s})
                edges.append({"from": f"file:{path}", "to": sid, "kind": "contains"})
        for n in notes:
            nid = f"note:{n.note_id}"
            nodes.append({"id": nid, "type": "note", "label": n.text[:60], "tags": n.tags})
            for path in files:
                if path in n.text:
                    edges.append({"from": nid, "to": f"file:{path}", "kind": "mentions"})
        for c in commits:
            cid = f"commit:{c['version']}"
            nodes.append({"id": cid, "type": "commit", "label": f"v{c['version']} · {c['actor']}"})
            for path in c.get("paths", []):
                if f"file:{path}" in {nd["id"] for nd in nodes}:
                    edges.append({"from": cid, "to": f"file:{path}", "kind": "touches"})
        return {"project_id": project_id, "nodes": nodes, "edges": edges,
                "stats": {"files": len(files), "symbols": sum(len(s) for s in files.values()),
                          "notes": len(notes), "commits": len(commits)}}

    # ── Contexto compacto y relevante (ahorro de tokens) ─────────────────────
    def context_for(self, project_id: str, paths: list[str]) -> dict:
        files = self._files_and_symbols(project_id)
        notes = self._memory.list(project_id, limit=100) if self._memory else []
        commits = self._history.list(project_id, limit=40) if self._history else []
        bundle: dict[str, dict] = {}
        for path in paths:
            related_notes = [n.text for n in notes if path in n.text]
            related_commits = [f"v{c['version']} ({c['actor']})"
                               for c in commits if path in c.get("paths", [])][-5:]
            bundle[path] = {
                "symbols": files.get(path, []),
                "notes": related_notes[-5:],
                "recent_commits": related_commits,
            }
        return {"project_id": project_id, "context": bundle,
                "hint": "Contexto compacto: usa los símbolos/notas/commits relevantes "
                        "en vez de leer archivos completos (ahorra tokens)."}
