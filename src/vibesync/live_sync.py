"""Daemon de sincronización EN VIVO de archivos (estilo Live Share).

Sin importar el IDE (corre como proceso aparte): observa tu carpeta de trabajo y
  * cuando guardas un archivo → lo manda al host (commit),
  * cuando otro cambia algo → lo escribe en tu disco al instante.

Los cambios se ven en tiempo real en todas las copias. Anti-eco por (sesión +
hash) para no rebotar tus propios cambios. Solo archivos de texto (ignora
binarios/grandes y rutas de sistema).

Uso (lee la conexión de `.vibesync.json` que dejó el join, o de variables):
    VIBESYNC_URL=…  VIBESYNC_PROJECT_ID=…  VIBESYNC_GUEST_TOKEN=…  \\
      VIBESYNC_WORKDIR=. python -m vibesync.live_sync
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid

import httpx

WORKDIR = os.path.abspath(os.environ.get("VIBESYNC_WORKDIR", "."))


def _load_conn() -> dict:
    """Conexión desde el entorno o desde `.vibesync.json` (lo deja el join)."""
    conf = {
        "url": os.environ.get("VIBESYNC_URL", ""),
        "project_id": os.environ.get("VIBESYNC_PROJECT_ID", ""),
        "token": os.environ.get("VIBESYNC_GUEST_TOKEN", ""),
    }
    path = os.path.join(WORKDIR, ".vibesync.json")
    if os.path.exists(path):
        try:
            j = json.loads(open(path, encoding="utf-8").read())
            conf["url"] = conf["url"] or j.get("host_url", "")
            conf["project_id"] = conf["project_id"] or j.get("project_id", "")
            conf["token"] = conf["token"] or j.get("guest_token", "")
        except (OSError, json.JSONDecodeError):
            pass
    # …o desde vibesync.mcp.json (lo que deja el cliente de unión / la extensión).
    mcpp = os.path.join(WORKDIR, "vibesync.mcp.json")
    if not all((conf["url"], conf["project_id"], conf["token"])) and os.path.exists(mcpp):
        try:
            env = json.loads(open(mcpp, encoding="utf-8").read())["mcpServers"]["vibesync"]["env"]
            conf["url"] = conf["url"] or env.get("VIBESYNC_URL", "")
            conf["project_id"] = conf["project_id"] or env.get("VIBESYNC_PROJECT_ID", "")
            conf["token"] = conf["token"] or env.get("VIBESYNC_GUEST_TOKEN", "")
        except (OSError, json.JSONDecodeError, KeyError):
            pass
    conf["url"] = conf["url"].rstrip("/")
    return conf


CONN = _load_conn()
URL, PROJECT_ID, TOKEN = CONN["url"], CONN["project_id"], CONN["token"]
SESSION_ID = "live-" + uuid.uuid4().hex[:8]

# Modos de sincronización (el agente/usuario eligen):
#   live   → todo automático en tiempo real (manda y aplica al instante).
#   safe   → manda tus cambios, pero NO sobrescribe un archivo que editaste local
#            (si chocaría, lo retiene y avisa). Evita sorpresas. (= "normal")
#   manual → SOLO recibe cambios de otros; los tuyos los mandas con el agente
#            (tool MCP vibesync_commit). Para trabajar y commitear deliberadamente.
# (Para apagarlo del todo: simplemente no corras este daemon.)
MODE = os.environ.get("VIBESYNC_SYNC_MODE", "live").lower()
if MODE not in ("live", "safe", "manual"):
    MODE = "live"

IGNORE_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea",
               ".vscode", ".pytest_cache", "dist", "build", ".mypy_cache"}
IGNORE_FILES = {"vibesync_mcp.py", "vibesync.mcp.json", ".vibesync.json", ".DS_Store"}
IGNORE_EXT = {".pyc", ".pyo", ".lock", ".log", ".tmp", ".swp", ".png", ".jpg",
              ".jpeg", ".gif", ".pdf", ".zip", ".gz", ".ico", ".woff", ".woff2"}
MAX_BYTES = 512 * 1024

_known: dict[str, str] = {}   # ruta relativa → hash del contenido conocido
_base: dict[str, str] = {}    # ruta → último contenido SINCRONIZADO (base del merge 3-way)


def log(m: str) -> None:
    print(m, flush=True)


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _remember(rel: str, content: str) -> None:
    _known[rel] = _h(content)
    _base[rel] = content


def _write(ab: str, text: str) -> None:
    os.makedirs(os.path.dirname(ab) or ".", exist_ok=True)
    with open(ab, "w", encoding="utf-8") as fh:
        fh.write(text)


def _merge3(base: str, ours: str, theirs: str) -> tuple[str, bool]:
    """Fusión 3-way estilo git. Devuelve (texto, hubo_conflicto).

    Limpio → fusiona ambos lados. Solapado → texto con marcadores
    <<<<<<< local / ======= / >>>>>>> remoto (no se pierde nada).
    """
    git = shutil.which("git")
    if git:
        d = tempfile.mkdtemp(prefix="vibesync-merge-")
        try:
            fo, fb, ft = (os.path.join(d, n) for n in ("ours", "base", "theirs"))
            for path, text in ((fo, ours), (fb, base), (ft, theirs)):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            p = subprocess.run([git, "merge-file", "-p", "-L", "local", "-L", "base",
                                "-L", "remoto", fo, fb, ft], capture_output=True, text=True)
            if p.returncode >= 0:
                return p.stdout, p.returncode != 0
        except OSError:
            pass
        finally:
            shutil.rmtree(d, ignore_errors=True)
    if ours == theirs:
        return ours, False
    return (f"<<<<<<< local\n{ours}\n=======\n{theirs}\n>>>>>>> remoto\n", True)


def _ignored(rel: str) -> bool:
    parts = rel.split(os.sep)
    if any(p in IGNORE_DIRS for p in parts):
        return True
    base = parts[-1]
    return base in IGNORE_FILES or os.path.splitext(base)[1].lower() in IGNORE_EXT


def _scan() -> dict[str, str]:
    """{ruta_relativa: contenido} de los archivos de texto del workdir."""
    out: dict[str, str] = {}
    for root, dirs, files in os.walk(WORKDIR):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        for name in files:
            ab = os.path.join(root, name)
            rel = os.path.relpath(ab, WORKDIR)
            if _ignored(rel):
                continue
            try:
                if os.path.getsize(ab) > MAX_BYTES:
                    continue
                with open(ab, encoding="utf-8") as fh:
                    out[rel.replace(os.sep, "/")] = fh.read()
            except (OSError, UnicodeDecodeError):
                continue  # binario o ilegible → no sincronizar
    return out


async def _commit(client: httpx.AsyncClient, changes: list[dict]) -> None:
    body = {"intent_id": "live-" + uuid.uuid4().hex[:10], "kind": "commit",
            "session_id": SESSION_ID, "changes": changes}
    r = await client.post("/intents", json=body, headers={"authorization": f"Bearer {TOKEN}"})
    if r.status_code >= 400:
        log(f"✗ commit rechazado ({r.status_code}): {r.text[:160]}")
    else:
        status = r.json().get("status")
        if status == "awaiting_approval":
            log("⏸ cambio retenido para aprobación (ruta protegida o secreto).")


async def _pull_initial(client: httpx.AsyncClient) -> None:
    """Trae el contenido que el host YA tiene (no solo los cambios futuros)."""
    try:
        r = await client.get("/pull", headers={"authorization": f"Bearer {TOKEN}"})
        if r.status_code < 300:
            data = r.json()
            files = data.get("files") or {}
            if files:
                _apply({"files": files, "version": data.get("version")})
            log(f"↓ estado inicial del host: {len(files)} archivo(s) (v{data.get('version')})")
    except Exception as exc:  # noqa: BLE001
        log(f"· no pude traer el estado inicial ({exc!r})")


async def _watch() -> None:
    """Observa el disco (polling) y manda los cambios locales al host."""
    for p, c in _scan().items():                             # 1) baseline local (no re-subir)
        _remember(p, c)
    async with httpx.AsyncClient(base_url=URL, timeout=60) as client:
        await _pull_initial(client)                          # 2) trae lo que el host ya tiene
        if MODE == "manual":                                 # solo recibe; tú commiteas con el agente
            log("modo manual: recibo cambios de otros; envía los tuyos con vibesync_commit")
            while True:
                await asyncio.sleep(3600)
        while True:
            await asyncio.sleep(1.0)
            current = _scan()
            changes: list[dict] = []
            for rel, content in current.items():
                if _known.get(rel) != _h(content):
                    changes.append({"path": rel, "op": "create" if rel not in _known
                                    else "update", "proposed_content": content})
                    _remember(rel, content)            # base = lo que mando (el host lo tendrá)
            for rel in [p for p in _known if p not in current]:        # borrados
                changes.append({"path": rel, "op": "delete"})
                _known.pop(rel, None)
                _base.pop(rel, None)
            if changes:
                names = ", ".join(c["path"] for c in changes[:4])
                log(f"→ enviando {len(changes)} cambio(s): {names}")
                try:
                    await _commit(client, changes)
                except httpx.HTTPError as exc:
                    log(f"· sin conexión al commitear ({exc!r})")


def _apply(payload: dict) -> None:
    """Aplica los cambios que llegan de otros SIN perder tu trabajo (nivel GitHub).

    - No tocaste el archivo → lo escribe.
    - Ambos cambiaron → fusión 3-way: limpia (auto) o con marcadores de conflicto.
      Nunca sobrescribe a ciegas.
    """
    applied = merged = held = conflicts = 0
    for rel, theirs in (payload.get("files") or {}).items():
        ab = os.path.join(WORKDIR, *rel.split("/"))   # "/" → separador del SO (Windows ok)
        cur = None
        if os.path.exists(ab):
            try:
                cur = open(ab, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                cur = None
        if cur is None:                                  # archivo nuevo para mí
            _write(ab, theirs); _remember(rel, theirs); applied += 1
            continue
        if cur == theirs:                                # ya idéntico
            _remember(rel, theirs)
            continue
        base = _base.get(rel)
        if base is None or cur == base:                  # no lo editaste desde la última sync
            _write(ab, theirs); _remember(rel, theirs); applied += 1
            continue
        # DIVERGENCIA: ambos editaron el mismo archivo
        if MODE == "safe":
            held += 1
            log(f"⚠ {rel}: lo editaste local; lo dejo intacto (modo safe)")
            continue
        text, conflict = _merge3(base, cur, theirs)      # fusión 3-way estilo git
        _write(ab, text)
        _base[rel] = theirs                              # base avanza a lo del host
        _known[rel] = _h(text)
        if conflict:
            conflicts += 1
            log(f"⚠ CONFLICTO en {rel}: fusioné con marcadores (<<<<<<<). Revísalo y guarda.")
        else:
            merged += 1
            log(f"⇄ {rel}: fusionado automático (ambos editaron, sin choque)")
    for rel in (payload.get("deletes") or []):
        try:
            os.remove(os.path.join(WORKDIR, *rel.split("/")))
        except OSError:
            pass
        _known.pop(rel, None)
        _base.pop(rel, None)
    deletes = len(payload.get("deletes") or [])
    if applied or merged or conflicts or held or deletes:
        log(f"← {applied} aplicado(s), {merged} fusionado(s), {conflicts} conflicto(s)"
            f"{f', {held} retenido(s)' if held else ''}{f', {deletes} borrado(s)' if deletes else ''}"
            f" (v{payload.get('version')})")


async def _listen() -> None:
    """Escucha el WebSocket del host y aplica los cambios de los demás."""
    try:
        import websockets
    except ModuleNotFoundError:
        sys.exit("Falta 'websockets'. Instala:  pip install websockets httpx")
    scheme = "wss" if URL.startswith("https") else "ws"
    host = URL.split("://", 1)[-1]
    ws_url = f"{scheme}://{host}/ws/agents?token={TOKEN}"
    backoff = 1
    while True:
        try:
            async with websockets.connect(ws_url, max_size=8 * 1024 * 1024) as ws:
                log("✓ conectado al host (sync en vivo activo)")
                backoff = 1
                async for raw in ws:
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if msg.get("type") != "files_changed":
                        continue
                    p = msg.get("payload", {})
                    if p.get("by") == SESSION_ID:      # anti-eco: no aplicar lo mío
                        continue
                    _apply(p)
        except Exception as exc:  # noqa: BLE001 - reconexión robusta
            log(f"· conexión caída ({type(exc).__name__}); reintento en {backoff}s")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


async def _main() -> None:
    if not URL or not PROJECT_ID or not TOKEN:
        sys.exit("Falta configuración. Define VIBESYNC_URL/PROJECT_ID/GUEST_TOKEN "
                 "o corre dentro de una carpeta con .vibesync.json")
    log(f"VibeSync live-sync [{MODE}] · {WORKDIR}  →  {URL}  (proyecto {PROJECT_ID})")
    await asyncio.gather(_watch(), _listen())


def main() -> None:
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        log("\nlive-sync detenido.")


if __name__ == "__main__":
    main()
