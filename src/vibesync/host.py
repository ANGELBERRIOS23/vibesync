"""Modo HOST-IDE: tu máquina es el cerebro, sin servidor que desplegar.

Inspirado en VS Code Live Share (un IDE hospeda, los demás se unen). Un comando:

    cd tu-repo && vibesync-host                 # solo en tu red/localhost
    cd tu-repo && vibesync-host --tunnel        # + URL pública https (Cloudflare)

  * genera secretos efímeros (sin configurar nada),
  * detecta el repo actual y lo registra como proyecto (con su espejo),
  * con --tunnel: abre un túnel Cloudflare y fija la URL pública automáticamente,
  * imprime el Mission Control, un LINK DE INVITACIÓN listo para mandar, y el MCP,
  * arranca el cerebro y limpia el túnel al salir.

No hay backend que desplegar: el host eres tú.
"""
from __future__ import annotations

import argparse
import atexit
import os
import secrets
import subprocess


def _git(args: list[str], cwd: str) -> str | None:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def _truthy(value: str | None) -> bool:
    return (value or "").lower() in ("1", "true", "yes", "on")


def main() -> None:
    parser = argparse.ArgumentParser(prog="vibesync-host", add_help=True)
    parser.add_argument("--tunnel", action="store_true",
                        help="expone el host con una URL pública https (Cloudflare)")
    parser.add_argument("--port", type=int, default=None, help="puerto local (def. 8000)")
    args, _ = parser.parse_known_args()
    use_tunnel = args.tunnel or _truthy(os.environ.get("VIBESYNC_TUNNEL"))

    cwd = os.getcwd()

    # 1) Secretos efímeros (no se persiste nada salvo que ya estén en el entorno).
    os.environ.setdefault("VIBESYNC_JWT_SECRET", secrets.token_urlsafe(48))
    boot = os.environ.get("VIBESYNC_HOST_BOOTSTRAP_TOKEN") or secrets.token_urlsafe(18)
    os.environ["VIBESYNC_HOST_BOOTSTRAP_TOKEN"] = boot
    os.environ.setdefault("VIBESYNC_WEBHOOK_SIGNING_SECRET", secrets.token_urlsafe(18))
    os.environ.setdefault("VIBESYNC_ENVIRONMENT", "dev")
    if args.port:
        os.environ["VIBESYNC_PORT"] = str(args.port)
    host = os.environ.get("VIBESYNC_HOST", "127.0.0.1")
    port = int(os.environ.get("VIBESYNC_PORT", "8000"))

    # 2) Detectar el repo actual.
    repo_root = _git(["rev-parse", "--show-toplevel"], cwd) or cwd
    name = os.path.basename(repo_root.rstrip("/")) or "workspace"
    project_id = name.lower().replace(" ", "-")
    trunk = _git(["rev-parse", "--abbrev-ref", "HEAD"], repo_root) or "main"
    remote = _git(["remote", "get-url", "origin"], repo_root) or repo_root

    # 3) Túnel (opcional) ANTES de crear la app: así la URL pública entra en la
    #    config (links de /share correctos + CORS restringido al exponerse).
    base = f"http://localhost:{port}"
    if use_tunnel:
        from vibesync.tunnel import QuickTunnel
        print("  Abriendo túnel Cloudflare…")
        tunnel = QuickTunnel(port)
        try:
            base = tunnel.start()
            os.environ["VIBESYNC_TUNNEL"] = "true"
            atexit.register(tunnel.stop)
        except Exception as exc:  # noqa: BLE001
            print(f"  ⚠ No se pudo abrir el túnel ({exc}); sigo en local {base}.")
    os.environ["VIBESYNC_PUBLIC_URL"] = base

    # 4) Importar la app DESPUÉS de fijar el entorno (settings lee el env).
    from vibesync.git import mirror
    from vibesync.main import app
    from vibesync.projects import Project

    mirror_path = f"/tmp/vibesync-mirror-{project_id}"
    # push_mode=host: el dueño (tú) hace el push con tu git; el central solo
    # coordina y NUNCA escribe en tu remoto (seguro para repos privados).
    project = Project(project_id=project_id, name=name, remote=remote,
                      trunk=trunk, mirror_path=mirror_path, push_mode="host")
    try:
        mirror.clone_or_open(remote, mirror_path, trunk)
        project.head_commit = mirror.head_commit(mirror_path)
    except Exception:  # noqa: BLE001 - remoto privado/sin token: espeja el local
        try:
            mirror.clone_or_open(repo_root, mirror_path, trunk)  # working tree local
            project.head_commit = mirror.head_commit(mirror_path)
        except Exception:  # noqa: BLE001 - sin espejo la coordinación igual funciona
            project.mirror_path = None
    app.state.projects.register(project)

    # 5) Token de host + un LINK DE INVITACIÓN listo para compartir.
    bundle = app.state.jwt_manager.issue_host_token(f"host:{name}", "host-session", project_id)
    inv = app.state.invites.create(
        project_id=project_id, host_url=base, repo_remote=project.remote, trunk=trunk,
        push_mode=project.push_mode, created_by=bundle.principal.subject,
        ttl=12 * 3600, max_uses=10)
    join_url = f"{base}/join/{inv.code}"

    exposure = ("PÚBLICO por túnel — cualquiera con el link entra; ciérralo al terminar"
                if use_tunnel else "solo localhost/LAN")
    print(f"""
╭───────────────────────────────────────────────────────────────╮
│  ◇ VibeSync — modo HOST (tu IDE es el cerebro, sin servidores)  │
╰───────────────────────────────────────────────────────────────╯
  Proyecto:        {name}  (tronco {trunk}, commit {project.head_commit or '—'})
  Alcance:         {exposure}
  Mission Control: {base}/?token={bundle.token}
  Compartir (manda este link):
    {join_url}

  Unir un IDE/colaborador (cualquier SO, sin instalar el paquete) — un comando:
    mac/Linux:  curl -fsSL {join_url}/client.py | python3 -
    Windows:    irm {join_url}/client.py | python -
  Baja el proyecto + el conector y deja la config MCP lista; luego: pip install mcp httpx
{"  ⚠ SEGURIDAD: el túnel NO tiene login; el bootstrap token es la llave maestra." if use_tunnel else ""}
{"    No lo compartas, y cierra el host (Ctrl+C) al terminar. Para prod: Cloudflare Access." if use_tunnel else ""}
  Ctrl+C para detener.
""")

    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
