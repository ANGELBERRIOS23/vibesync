"""Detección de secretos en cambios propuestos (pre-commit, sin IA).

Heurística determinista: busca claves/credenciales típicas en el contenido que un
agente quiere consolidar. Si hay coincidencias, VibeSync NO bloquea a ciegas —
exige **aprobación humana** (el dueño ve el hallazgo y decide). Mejor un humano
confirmando un fixture legítimo que un token real filtrado al repo.
"""
from __future__ import annotations

import re

# (etiqueta, patrón). Patrones conservadores para minimizar falsos positivos.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("clave privada", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("token de GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("API key de OpenAI", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("token de Slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("token de Google", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("bot de Telegram", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
    # Asignaciones tipo SECRET=..., API_KEY: "..." con un valor no trivial.
    ("posible credencial en asignación", re.compile(
        r"(?i)(?:secret|password|passwd|api[_-]?key|access[_-]?token|private[_-]?key)"
        r"\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+]{12,}")),
]

# No alarmar por placeholders evidentes.
_PLACEHOLDER = re.compile(r"(?i)(change[_-]?me|your[_-]?|example|placeholder|xxxx+|<[^>]+>|\.{3})")


def scan(text: str | None, *, filename: str = "") -> list[str]:
    """Devuelve etiquetas de los secretos detectados (vacío = limpio)."""
    if not text:
        return []
    hits: list[str] = []
    for label, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            if _PLACEHOLDER.search(m.group(0)):
                continue
            prefix = f"{filename}: " if filename else ""
            hits.append(f"{prefix}{label}")
            break  # una vez por etiqueta y archivo basta para alertar
    return hits


def scan_changes(files: dict[str, str | None]) -> list[str]:
    """Escanea un mapa {ruta: contenido} y agrega los hallazgos."""
    out: list[str] = []
    for path, content in files.items():
        out.extend(scan(content, filename=path))
    return out
