"""Operaciones Git locales (espejo del servidor y working copy del IDE).

Envoltorios finos sobre el CLI ``git`` (subprocess) con timeouts y soporte de
token para repos privados. Incluye un **análisis de seguridad de actualización**
(``update_verdict``) para que el auto-pull NUNCA rompa la copia local: solo se
hace pull cuando es un fast-forward limpio; si podría romper, se sostiene.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

_GIT_TIMEOUT = 60  # segundos; evita que un git colgado bloquee el proceso


class GitError(RuntimeError):
    """Un comando git falló o expiró."""


def _auth_args(remote: str, token: str | None) -> list[str]:
    """Inyecta el token vía cabecera (no se persiste en la config del repo)."""
    if token and remote.startswith("http"):
        return ["-c", f"http.extraHeader=Authorization: Bearer {token}"]
    return []


def _run(args: list[str], cwd: str | Path | None = None, *, ok_codes=(0,)) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            capture_output=True, text=True, timeout=_GIT_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {' '.join(args)} expiró tras {_GIT_TIMEOUT}s") from exc
    if proc.returncode not in ok_codes:
        raise GitError(f"git {' '.join(args)} -> {proc.returncode}: {proc.stderr.strip()}")
    return proc.returncode, proc.stdout.strip()


def _out(args: list[str], cwd: str | Path | None = None) -> str:
    return _run(args, cwd)[1]


# ── Clonar / abrir / traer ──────────────────────────────────────────────────
def clone_or_open(remote: str, path: str | Path, trunk: str = "main", token: str | None = None) -> None:
    path = Path(path)
    if (path / ".git").exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    _run([*_auth_args(remote, token), "clone", "--branch", trunk, remote, str(path)])


def fetch(path: str | Path, trunk: str = "main", token: str | None = None) -> None:
    remote = _out(["remote", "get-url", "origin"], cwd=path)
    _run([*_auth_args(remote, token), "fetch", "origin", trunk], cwd=path)


def pull_ff(path: str | Path, trunk: str = "main", token: str | None = None) -> str:
    fetch(path, trunk, token)
    _run(["merge", "--ff-only", f"origin/{trunk}"], cwd=path)
    return head_commit(path)


# ── Lectura de estado ───────────────────────────────────────────────────────
def head_commit(path: str | Path) -> str:
    return _out(["rev-parse", "--short", "HEAD"], cwd=path)


def head_subject(path: str | Path) -> str:
    return _out(["log", "-1", "--pretty=%s"], cwd=path)


def is_dirty(path: str | Path) -> bool:
    return bool(_out(["status", "--porcelain"], cwd=path))


def dirty_files(path: str | Path) -> set[str]:
    """Archivos con cambios locales (modificados/staged + sin rastrear).

    Usa `diff --name-only HEAD` + `ls-files --others` (una ruta por línea), que
    son robustos al `.strip()` de la salida — a diferencia de `status
    --porcelain`, cuyo espacio inicial se perdería y desalinearía el parseo.
    """
    modified = _out(["diff", "--name-only", "HEAD"], cwd=path)
    untracked = _out(["ls-files", "--others", "--exclude-standard"], cwd=path)
    files: set[str] = set()
    for blob in (modified, untracked):
        files.update(line.strip() for line in blob.splitlines() if line.strip())
    return files


def _is_ancestor(path: str | Path, a: str, b: str) -> bool:
    code, _ = _run(["merge-base", "--is-ancestor", a, b], cwd=path, ok_codes=(0, 1))
    return code == 0


def _changed_files(path: str | Path, a: str, b: str) -> set[str]:
    out = _out(["diff", "--name-only", a, b], cwd=path)
    return set(out.splitlines()) if out else set()


# ── Análisis de seguridad de actualización ──────────────────────────────────
@dataclass
class UpdateVerdict:
    kind: str            # up_to_date | fast_forward | dirty_safe | conflict_risk | diverged
    safe_to_pull: bool
    reason: str
    incoming_files: list[str]
    local_changes: list[str]


def update_verdict(path: str | Path, trunk: str = "main", token: str | None = None) -> UpdateVerdict:
    """Decide si actualizar la copia local es seguro, SIN tocar nada todavía."""
    fetch(path, trunk, token)
    local = _out(["rev-parse", "HEAD"], cwd=path)
    remote = _out(["rev-parse", f"origin/{trunk}"], cwd=path)

    if local == remote:
        return UpdateVerdict("up_to_date", False, "Ya estás al día.", [], [])

    if not _is_ancestor(path, local, remote):
        # Tienes commits locales que no están arriba → un pull no es fast-forward.
        return UpdateVerdict(
            "diverged", False,
            "Tienes commits locales no publicados; el pull NO es fast-forward (podría romper).",
            sorted(_changed_files(path, local, remote)), [],
        )

    incoming = _changed_files(path, local, remote)
    dirty = dirty_files(path)
    overlap = sorted(dirty & incoming)
    if overlap:
        return UpdateVerdict(
            "conflict_risk", False,
            f"Estás editando archivos que también cambiaron arriba: {overlap}.",
            sorted(incoming), sorted(dirty),
        )
    if dirty:
        # Cambios locales en OTROS archivos: el fast-forward no los toca → es seguro.
        return UpdateVerdict(
            "dirty_safe", True,
            "Tienes cambios locales en otros archivos; el fast-forward no los afecta.",
            sorted(incoming), sorted(dirty),
        )
    return UpdateVerdict("fast_forward", True, "Actualización limpia (fast-forward).",
                         sorted(incoming), [])


def three_way_merge(base: str, ours: str, theirs: str) -> tuple[str, int]:
    """Fusión 3-way determinista (sin IA), igual que git, con ``git merge-file``.

    Devuelve ``(texto_fusionado, n_conflictos)``: ``0`` = fusión limpia (cambios
    no solapados se combinan solos); ``> 0`` = conflicto real (el texto trae
    marcadores ``<<<<<<<``), exactamente como en git.
    """
    paths: list[str] = []
    try:
        for content in (ours, base, theirs):       # orden: current, base, other
            f = tempfile.NamedTemporaryFile("w", suffix=".vsmerge", delete=False, encoding="utf-8")
            f.write(content or "")
            f.close()
            paths.append(f.name)
        proc = subprocess.run(["git", "merge-file", "-p", *paths],
                              capture_output=True, text=True, timeout=_GIT_TIMEOUT)
        if proc.returncode < 0:
            raise GitError(f"git merge-file falló: {proc.stderr.strip()}")
        return proc.stdout, max(proc.returncode, 0)
    except subprocess.TimeoutExpired as exc:
        raise GitError("git merge-file expiró") from exc
    finally:
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                pass
