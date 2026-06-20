"""Túnel Cloudflare integrado — expón el host con una URL pública https sin abrir
puertos ni tocar el router. Descarga ``cloudflared`` si hace falta (cache local).

Es para PRUEBAS / colaboración rápida: usa una *quick tunnel* efímera
(``*.trycloudflare.com``), sin cuenta. Para producción estable usa un **túnel con
nombre + Cloudflare Access** (autenticación DELANTE del host) o despliega en un
VPS — ver docs/security.md. Una quick tunnel NO tiene auth: cualquiera con la URL
llega al host, así que ciérrala al terminar.
"""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

_CACHE = Path.home() / ".vibesync" / "bin"
_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
_RELEASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/"


def _asset() -> str:
    sysname = platform.system().lower()
    arch = platform.machine().lower()
    a = "arm64" if arch in ("arm64", "aarch64") else "amd64"
    if sysname == "darwin":
        return f"cloudflared-darwin-{a}.tgz"
    if sysname == "windows":
        return "cloudflared-windows-amd64.exe"
    return f"cloudflared-linux-{a}"


def ensure_cloudflared() -> str:
    """Ruta a ``cloudflared``: del PATH, del cache, o lo descarga (una vez)."""
    found = shutil.which("cloudflared")
    if found:
        return found
    is_win = platform.system().lower() == "windows"
    dest = _CACHE / ("cloudflared.exe" if is_win else "cloudflared")
    if dest.exists():
        return str(dest)
    _CACHE.mkdir(parents=True, exist_ok=True)
    asset = _asset()
    tmp = _CACHE / asset
    urllib.request.urlretrieve(_RELEASE + asset, tmp)  # noqa: S310 - URL fija de releases
    if asset.endswith(".tgz"):
        with tarfile.open(tmp) as tf:
            member = tf.getmember("cloudflared")
            tf.extract(member, _CACHE)
        tmp.unlink()
    else:
        tmp.rename(dest)
    dest.chmod(0o755)
    return str(dest)


class QuickTunnel:
    """Maneja el subproceso de una quick tunnel y expone su URL pública."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._proc: subprocess.Popen | None = None
        self.url: str | None = None

    def start(self, timeout: float = 30.0) -> str:
        binary = ensure_cloudflared()
        self._proc = subprocess.Popen(
            [binary, "tunnel", "--url", f"http://localhost:{self._port}", "--no-autoupdate"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        assert self._proc.stdout is not None
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = self._proc.stdout.readline()
            if not line:
                if self._proc.poll() is not None:
                    raise RuntimeError("cloudflared terminó antes de publicar la URL.")
                continue
            match = _URL_RE.search(line)
            if match:
                self.url = match.group(0)
                return self.url
        self.stop()
        raise TimeoutError("cloudflared no publicó la URL a tiempo.")

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
