"""Verificación "tests en el loop" del resultado fusionado.

Antes de consolidar una fusión, se aplica el contenido fusionado a una **copia
aislada** del espejo del proyecto y se corre un comando de verificación. Solo si
pasa (exit 0) se consolida; si falla, se escala a un humano.

Comando por defecto: `python -m py_compile <archivos .py>` — solo PARSEA (no
ejecuta), así que es seguro sin sandbox. Para correr una suite real
(`pytest -q`), configúralo en `VIBESYNC_VERIFY_COMMAND`.

⚠️  SEGURIDAD: correr una suite real EJECUTA el código propuesto por agentes.
En producción, este paso DEBE correr en un sandbox aislado (contenedor/gVisor/
microVM), nunca en el host. El default `py_compile` no ejecuta nada.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass


@dataclass
class VerifyResult:
    passed: bool
    command: str
    output: str

    def to_dict(self) -> dict:
        return {"passed": self.passed, "command": self.command, "output": self.output[-1200:]}


class Verifier:
    def __init__(self, command: str | None = None, *, timeout: int = 60) -> None:
        self._command = command
        self._timeout = timeout

    def verify(self, merged: dict[str, str], *, mirror_path: str | None = None) -> VerifyResult:
        workdir = tempfile.mkdtemp(prefix="vibesync-verify-")
        try:
            if mirror_path and os.path.isdir(mirror_path):
                root = os.path.join(workdir, "repo")
                shutil.copytree(mirror_path, root, ignore=shutil.ignore_patterns(".git"))
            else:
                root = workdir
            for path, content in merged.items():
                fp = os.path.join(root, path)
                os.makedirs(os.path.dirname(fp) or root, exist_ok=True)
                with open(fp, "w", encoding="utf-8") as fh:
                    fh.write(content)
            command = self._command or self._default_command(merged)
            try:
                proc = subprocess.run(command, cwd=root, shell=True, capture_output=True,
                                      text=True, timeout=self._timeout)
                out = (proc.stdout + proc.stderr).strip()
                return VerifyResult(proc.returncode == 0, command, out)
            except subprocess.TimeoutExpired:
                return VerifyResult(False, command, f"verificación expiró tras {self._timeout}s")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    @staticmethod
    def _default_command(merged: dict[str, str]) -> str:
        pys = [p for p in merged if p.endswith(".py")]
        if not pys:
            return "exit 0"
        return f'"{sys.executable}" -m py_compile ' + " ".join(pys)
