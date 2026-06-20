"""Share links tipo Live Share: comparte un proyecto con un clic.

Flujo:
  1. Un miembro llama `POST /share` (o el tool MCP `vibesync_share`) → recibe un
     link.
  2. Lo pasa. La otra persona abre el link → `GET /join/{code}` (página) →
     "Abrir en VS Code/Cursor" (deep link a la extensión).
  3. La extensión canjea el código (`POST /join/{code}/accept`), descarga el
     proyecto (clona el remoto o baja el `/archive`), lo abre y configura el
     MCP/auto-sync. Lista para mandar cambios — sin que el invitado configure nada.
"""
from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from starlette.background import BackgroundTask

from vibesync import ATTRIBUTION_NOTICE
from vibesync.api.deps import get_principal
from vibesync.models.schemas import Principal

router = APIRouter(tags=["share"])

EXT_ID = "angelberrios.vibesync"


def _uris(host: str, code: str) -> dict:
    q = f"join?code={code}&host={quote(host, safe='')}"
    return {
        "join_url": f"{host}/join/{code}",
        "vscode_uri": f"vscode://{EXT_ID}/{q}",
        "cursor_uri": f"cursor://{EXT_ID}/{q}",
    }


@router.post("/share")
def create_share(request: Request, ttl_hours: int = 24, max_uses: int = 20,
                 principal: Principal = Depends(get_principal)):
    """Genera un link de invitación para el proyecto del solicitante."""
    pid = principal.project_id
    if not pid:
        raise HTTPException(status_code=400, detail="Tu token no trae project_id.")
    settings = request.app.state.settings
    project = request.app.state.projects.get(pid)
    host = settings.public_url.rstrip("/")
    inv = request.app.state.invites.create(
        project_id=pid, host_url=host,
        repo_remote=(project.remote if project else None),
        trunk=(project.trunk if project else "main"),
        push_mode=(project.push_mode if project else "cloud"),
        created_by=principal.subject, ttl=ttl_hours * 3600, max_uses=max_uses)
    return {"code": inv.code, "project_id": pid, "expires_at": inv.expires_at,
            **_uris(host, inv.code)}


@router.get("/join/{code}", response_class=HTMLResponse)
def join_page(code: str, request: Request) -> HTMLResponse:
    inv = request.app.state.invites.get(code)
    host = request.app.state.settings.public_url.rstrip("/")
    if inv is None or not inv.valid():
        return HTMLResponse(_PAGE_INVALID, status_code=410)
    u = _uris(host, code)
    page = (_PAGE.replace("{{PROJECT}}", inv.project_id)
                 .replace("{{VSCODE}}", u["vscode_uri"]).replace("{{CURSOR}}", u["cursor_uri"])
                 .replace("{{HOST}}", host).replace("{{CODE}}", code))
    return HTMLResponse(page)


@router.post("/join/{code}/accept")
def accept(code: str, request: Request):
    """La extensión canjea el código y obtiene todo para unirse (sin auth previa)."""
    inv = request.app.state.invites.consume(code)
    if inv is None:
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    bundle = request.app.state.jwt_manager.issue_guest_token(
        session_id=f"join-{code[:6]}-{inv.uses}", issued_by=inv.created_by,
        agent_kind="ide-join", project_id=inv.project_id)
    return {
        "host_url": inv.host_url, "project_id": inv.project_id, "trunk": inv.trunk,
        "repo_remote": inv.repo_remote, "push_mode": inv.push_mode,
        "archive_url": f"{inv.host_url}/join/{code}/archive",
        "token": bundle.token, "session_id": bundle.principal.session_id,
        "attribution": ATTRIBUTION_NOTICE,
    }


@router.get("/join/{code}/archive")
def archive(code: str, request: Request):
    """Descarga el proyecto como tar.gz (fallback si no hay remoto Git accesible)."""
    inv = request.app.state.invites.get(code)
    if inv is None or not inv.valid():
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    project = request.app.state.projects.get(inv.project_id)
    if not project or not project.mirror_path or not os.path.isdir(project.mirror_path):
        raise HTTPException(status_code=404, detail="El proyecto no tiene espejo para empaquetar.")
    tmp = tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False)
    tmp.close()
    with tarfile.open(tmp.name, "w:gz") as tf:
        tf.add(project.mirror_path, arcname=inv.project_id)
    return FileResponse(tmp.name, media_type="application/gzip",
                        filename=f"{inv.project_id}.tar.gz",
                        background=BackgroundTask(os.remove, tmp.name))


@router.get("/join/{code}/client.py")
def join_client(code: str, request: Request):
    """Cliente de unión stdlib (cualquier SO, sin pip ni extensión).

    `curl … | python3 -` (mac/Linux) o `irm … | python -` (Windows): baja el
    proyecto **y el conector**, y deja la config MCP lista (`vibesync.mcp.json`).
    """
    inv = request.app.state.invites.get(code)
    if inv is None or not inv.valid():
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    host = request.app.state.settings.public_url.rstrip("/")
    script = _CLIENT.replace("{{HOST}}", host).replace("{{CODE}}", code)
    return PlainTextResponse(script, media_type="text/x-python")


@router.get("/join/{code}/connector.py")
def join_connector(code: str, request: Request):
    """Sirve el conector MCP **autónomo** (solo requiere `pip install mcp httpx`).

    Así el invitado NO necesita el paquete `vibesync-mcp` instalado: corre este
    archivo con `python`. Es el mismo conector del repo, servido como texto.
    """
    inv = request.app.state.invites.get(code)
    if inv is None or not inv.valid():
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    import vibesync
    src = Path(vibesync.__file__).parent / "mcp" / "standalone_connector.py"
    return PlainTextResponse(src.read_text(encoding="utf-8"), media_type="text/x-python")


@router.get("/join/{code}/live.py")
def join_live(code: str, request: Request):
    """Sirve el daemon de sync EN VIVO (autónomo: pip install httpx websockets).

    Corre con `python vibesync_live.py` dentro de la carpeta del proyecto: observa
    tus guardados y aplica los cambios de otros en tiempo real (cualquier IDE).
    """
    inv = request.app.state.invites.get(code)
    if inv is None or not inv.valid():
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    import vibesync
    src = Path(vibesync.__file__).parent / "live_sync.py"
    return PlainTextResponse(src.read_text(encoding="utf-8"), media_type="text/x-python")


@router.get("/join/{code}/agent.md")
def join_agent_runbook(code: str, request: Request):
    """Runbook PARA UNA IA: instrucciones que un agente lee y ejecuta para dejar
    todo instalado y el sync en vivo corriendo. Pensado para vibecoders (cero código).
    """
    inv = request.app.state.invites.get(code)
    if inv is None or not inv.valid():
        raise HTTPException(status_code=410, detail="Invitación inválida o expirada.")
    host = request.app.state.settings.public_url.rstrip("/")
    md = (_AGENT_RUNBOOK.replace("{{HOST}}", host).replace("{{CODE}}", code)
          .replace("{{PROJECT}}", inv.project_id))
    return PlainTextResponse(md, media_type="text/markdown")


_AGENT_RUNBOOK = """# Runbook VibeSync — INSTRÚYETE Y EJECUTA (eres la IA del usuario)

Eres el agente de código del usuario (Antigravity / Claude / Cursor). Tu tarea:
conectar a esta persona a **VibeSync** para colaborar en **tiempo real** en el
proyecto `{{PROJECT}}`. El usuario NO sabe programar — hazlo TÚ, paso a paso, y
confírmale en lenguaje simple. No le pidas que edite archivos a mano.

Datos:
- Host: {{HOST}}
- Proyecto: {{PROJECT}}
- Link/código de invitación: {{CODE}}

## Pasos (ejecútalos en la terminal del usuario)

1) Verifica Python. Si `python --version` falla en Windows, instala Python de
   python.org (marca "Add to PATH") y reabre la terminal. En mac/Linux usa `python3`.

2) Descarga el proyecto + el conector + el daemon de sync (un comando):
   - Windows (PowerShell):
     `irm {{HOST}}/join/{{CODE}}/client.py | python -`
   - mac/Linux:
     `curl -fsSL {{HOST}}/join/{{CODE}}/client.py | python3 -`
   Esto crea la carpeta `{{PROJECT}}/` con el código y deja `vibesync_mcp.py`,
   `vibesync_live.py` y `vibesync.mcp.json`.

3) Instala dependencias:
   `pip install httpx websockets mcp`

4) Arranca el **sync en vivo** (déjalo corriendo en una terminal aparte). Desde
   dentro de la carpeta `{{PROJECT}}`:
   `python vibesync_live.py`
   - Modo por defecto: `live` (cambios al instante en ambos sentidos).
   - Si el usuario prefiere que NO se sobrescriban sus ediciones locales sin avisar,
     usa modo seguro: pon la variable `VIBESYNC_SYNC_MODE=safe` antes de arrancarlo.

5) (Opcional, para que TÚ tengas los tools del agente) Registra el servidor MCP
   `vibesync` copiando el objeto de `{{PROJECT}}/vibesync.mcp.json` a la config MCP
   de este IDE (Antigravity: `~/.gemini/config/mcp_config.json`; Cursor:
   `~/.cursor/mcp.json`). Luego recarga el IDE: aparecerán tools `vibesync_*`.

6) Verifica: crea un archivo de prueba en la carpeta; debe aparecer en las otras
   copias en segundos. Dile al usuario: "✅ Sync en vivo activo: lo que guardes se
   comparte solo, en tiempo real."

## Cómo se usa (explícaselo simple al usuario)
- Trabaja normal: guarda archivos → se sincronizan solos con el equipo.
- `vibesync_live.py` debe quedar corriendo (es el que sincroniza). Si lo cierras,
  se pausa; vuélvelo a abrir para reanudar.
- Si pega un link nuevo, repite el paso 2 para reconectar.
"""


_CLIENT = '''#!/usr/bin/env python3
"""Cliente de union VibeSync (stdlib). Baja el proyecto + el conector y deja la
config MCP lista. Despues solo: pip install mcp httpx"""
import io, json, os, sys, tarfile, urllib.request

HOST = "{{HOST}}"
CODE = "{{CODE}}"


def _open(path, method="GET"):
    return urllib.request.urlopen(urllib.request.Request(HOST + path, method=method), timeout=120)


def main():
    print("VibeSync - uniendome a", HOST)
    try:
        acc = json.load(_open("/join/" + CODE + "/accept", "POST"))
    except Exception as exc:  # noqa: BLE001
        print("x invitacion invalida o expirada:", exc)
        sys.exit(1)
    pid = acc["project_id"]
    cwd = os.getcwd()
    aux = ("vibesync_mcp.py", "vibesync_live.py", "vibesync.mcp.json", ".vibesync.json")
    # ¿Ya estás DENTRO del proyecto? Re-ejecutar el link no debe anidar ni re-clonar.
    inside = os.path.basename(cwd) == pid or os.path.exists(os.path.join(cwd, "vibesync.mcp.json"))
    dest = cwd if inside else os.path.abspath(pid)
    os.makedirs(dest, exist_ok=True)
    has_project = any(n for n in os.listdir(dest) if n not in aux)
    if has_project:
        print("- ya tienes el proyecto en", dest)
        print("  -> solo REFRESCO la conexion (no re-descargo, no sobrescribo tu trabajo)")
    else:
        print("- descargando proyecto", pid, "...")
        data = urllib.request.urlopen(acc["archive_url"], timeout=120).read()
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            members = []
            for m in tf.getmembers():
                parts = m.name.split("/", 1)
                if len(parts) < 2:
                    continue              # salta la carpeta raiz contenedora
                m.name = parts[1]         # quita el dir de nivel superior (no anidar)
                members.append(m)
            try:
                tf.extractall(dest, members=members, filter="data")
            except TypeError:
                tf.extractall(dest, members=members)
    print("- descargando conector + daemon de sync en vivo ...")
    conn_path = os.path.join(dest, "vibesync_mcp.py")
    with open(conn_path, "wb") as fh:
        fh.write(_open("/join/" + CODE + "/connector.py").read())
    try:
        with open(os.path.join(dest, "vibesync_live.py"), "wb") as fh:
            fh.write(_open("/join/" + CODE + "/live.py").read())
    except Exception:  # noqa: BLE001 - opcional
        pass
    server = {"command": "python", "args": [conn_path],
              "env": {"VIBESYNC_URL": HOST, "VIBESYNC_PROJECT_ID": pid,
                      "VIBESYNC_GUEST_TOKEN": acc["token"]}}
    with open(os.path.join(dest, "vibesync.mcp.json"), "w") as fh:
        json.dump({"mcpServers": {"vibesync": server}}, fh, indent=2)
    # AUTO-CONFIG: mete el server en la config MCP del IDE que tengas instalado
    # (sin pisar lo demas). Ya no hay que copiar nada a mano.
    home = os.path.expanduser("~")
    candidates = [
        (os.path.join(dest, ".mcp.json"), "mcpServers", True),
        (os.path.join(dest, ".vscode", "mcp.json"), "servers", True),
        (os.path.join(home, ".gemini", "config", "mcp_config.json"), "mcpServers",
         os.path.isdir(os.path.join(home, ".gemini"))),          # Antigravity
        (os.path.join(home, ".cursor", "mcp.json"), "mcpServers",
         os.path.isdir(os.path.join(home, ".cursor"))),          # Cursor
        (os.path.join(home, ".codeium", "windsurf", "mcp_config.json"), "mcpServers",
         os.path.isdir(os.path.join(home, ".codeium"))),         # Windsurf
    ]
    autoconf = []
    for path, key, cond in candidates:
        if not cond:
            continue
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = {}
            if os.path.exists(path):
                try:
                    data = json.loads(open(path, encoding="utf-8").read())
                except (OSError, ValueError):
                    data = {}
            data.setdefault(key, {})
            data[key]["vibesync"] = server
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
            autoconf.append(path)
        except OSError:
            pass
    print()
    print("LISTO. Proyecto + conector + daemon en:", dest)
    cd = "" if dest == cwd else 'cd "' + dest + '" && '
    print()
    print("[A] SYNC EN VIVO (recomendado - cambios al instante, cualquier IDE):")
    print("      pip install httpx websockets")
    print("      " + cd + "python vibesync_live.py    (dejalo corriendo)")
    print("[B] Tools del agente (MCP) - ya quedo auto-configurado en:")
    for p in autoconf:
        print("      " + p)
    print("      -> pip install mcp httpx ; RECARGA tu IDE -> tools vibesync_*")
    if not autoconf:
        print("      (no detecte IDE; copia vibesync.mcp.json a tu config MCP)")
    print("Si el token expira, vuelve a correr esto para refrescarlo.")


if __name__ == "__main__":
    main()
'''


_PAGE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Unirse a {{PROJECT}} · VibeSync</title><style>
body{margin:0;background:#0d1117;color:#e6edf3;font:16px/1.6 -apple-system,Segoe UI,Roboto,Arial,sans-serif;
display:flex;min-height:100vh;align-items:center;justify-content:center}
.card{background:#161b22;border:1px solid #30363d;border-radius:16px;padding:36px;max-width:520px;text-align:center}
.dia{width:26px;height:26px;background:#2dd4bf;transform:rotate(45deg);border-radius:5px;margin:0 auto 14px}
h1{font-size:22px;margin:0 0 4px}.mut{color:#8b949e}.proj{color:#2dd4bf;font-weight:700}
a.btn{display:block;margin:10px 0;padding:13px;border-radius:10px;text-decoration:none;font-weight:700}
.primary{background:#2dd4bf;color:#08240f}.sec{background:#1c2128;color:#e6edf3;border:1px solid #30363d}
.small{font-size:13px}code{background:#0b0e13;padding:2px 6px;border-radius:5px;font-size:12px}
hr{border:0;border-top:1px solid #30363d;margin:22px 0}
.aibox{background:#0b0e13;border:1px solid #2dd4bf;border-radius:12px;padding:14px;margin:14px 0;text-align:left}
.aihdr{font-weight:700;color:#2dd4bf;margin-bottom:6px}
.aicmd{display:block;background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px;
font-size:12px;color:#e6edf3;margin:8px 0;white-space:pre-wrap;word-break:break-word}
.cmd{position:relative;background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 70px 10px 10px;
margin:6px 0;text-align:left}
.cmd code{background:none;padding:0;color:#e6edf3;white-space:pre-wrap;word-break:break-all}
.cmdcopy{position:absolute;top:8px;right:8px;background:#2dd4bf;color:#08240f;border:0;border-radius:6px;
padding:4px 10px;font-size:11px;font-weight:700;cursor:pointer}
</style></head><body><div class="card">
<div class="dia"></div>
<h1>Te invitaron a colaborar</h1>
<p class="mut">Proyecto <span class="proj">{{PROJECT}}</span> en VibeSync</p>
<div class="aibox">
<div class="aihdr">🤖 ¿Programas con una IA? (Antigravity · Claude · Cursor)</div>
<p class="mut small" style="margin:0">La forma más fácil: copia esto y <b>pégaselo a tu IA</b>. Ella lo instala todo y deja el sync en vivo corriendo:</p>
<code class="aicmd" id="aicmd">Conéctame a VibeSync para colaborar en tiempo real. Descarga y sigue EXACTAMENTE este runbook paso a paso, en mi máquina: {{HOST}}/join/{{CODE}}/agent.md  — al terminar deja el sync en vivo (python vibesync_live.py) corriendo y confírmame en simple.</code>
<button class="btn primary" onclick="vsCopy()" style="margin:0">📋 Copiar para mi IA</button>
</div>
<hr>
<p class="mut small">…o a mano:</p>
<a class="btn sec" href="{{HOST}}/join/{{CODE}}/archive">⬇ Descargar proyecto (.tar.gz)</a>
<p class="mut small">Sin instalar nada — solo el navegador.</p>
<a class="btn sec" href="{{VSCODE}}">Abrir en VS Code</a>
<a class="btn sec" href="{{CURSOR}}">Abrir en Cursor</a>
<p class="mut small">Los botones de IDE requieren la extensión VibeSync (<b>próximamente</b> en
Open VSX / Marketplace).</p>
<hr>
<p class="mut small"><b>Funciona ya — en cualquier SO, solo necesitas Python.</b> Un comando (usa el botón <b>Copiar</b>, copia el comando completo):</p>
<p class="small mut" style="text-align:left;margin:6px 0 0">macOS / Linux</p>
<div class="cmd"><button class="cmdcopy" onclick="cpc(this)">Copiar</button><code>curl -fsSL {{HOST}}/join/{{CODE}}/client.py | python3 -</code></div>
<p class="small mut" style="text-align:left;margin:10px 0 0">Windows (PowerShell)</p>
<div class="cmd"><button class="cmdcopy" onclick="cpc(this)">Copiar</button><code>irm {{HOST}}/join/{{CODE}}/client.py | python -</code></div>
<p class="mut small">Baja el proyecto + el conector y <b>auto-configura el MCP</b> de tu IDE (no copias tokens a mano).</p>
<script>
function vsCopy(){var t=document.getElementById('aicmd').innerText;
navigator.clipboard.writeText(t).then(function(){var b=document.querySelector('.aibox button');
b.textContent='✅ ¡Copiado! Pégalo en tu IA';setTimeout(function(){b.textContent='📋 Copiar para mi IA'},1800);});}
function cpc(b){var t=b.parentElement.querySelector('code').innerText;
navigator.clipboard.writeText(t).then(function(){var o=b.textContent;b.textContent='✅ copiado';
setTimeout(function(){b.textContent=o;},1500);});}
</script>
</div></body></html>"""

_PAGE_INVALID = """<!doctype html><meta charset="utf-8"><body style="background:#0d1117;color:#e6edf3;
font-family:Arial;display:flex;height:100vh;align-items:center;justify-content:center">
<div style="text-align:center"><h1>Invitación expirada o inválida</h1>
<p style="color:#8b949e">Pídele a quien te invitó que genere un link nuevo.</p></div></body>"""
