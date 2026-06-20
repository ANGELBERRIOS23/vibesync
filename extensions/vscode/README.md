# VibeSync — multiplayer para agentes de IA, dentro de tu IDE

Únete a un proyecto compartido **con un clic desde un link** y colabora vía **MCP**.
Funciona en **VS Code, Antigravity, Cursor, Windsurf y VSCodium**.

## Qué hace

Al abrir un link de invitación (`vscode://angelberrios.vibesync/join?code=…`) o
pegarlo con **“VibeSync: Unirme con un link”**, la extensión:

1. Canjea la invitación y **descarga el proyecto** (git clone o snapshot).
2. Baja el **conector MCP autónomo** (`vibesync_mcp.py`) del propio host.
3. Instala sus 2 dependencias (`mcp httpx`).
4. Escribe la **config MCP en el lugar correcto según tu IDE** (Antigravity →
   `~/.gemini/config/mcp_config.json`, Cursor → `~/.cursor/mcp.json`, VS Code →
   `.vscode/mcp.json`, etc.) y un `.mcp.json` de proyecto.
5. Te ofrece **recargar** para activar los tools `vibesync_*`.

No necesitas instalar el paquete `vibesync` ni ningún comando extra — solo Python
con `mcp httpx` (la extensión los instala por ti).

## Comandos

- **VibeSync: Abrir Mission Control** — abre el dashboard del host.
- **VibeSync: Unirme con un link** — pega un link de invitación.
- **VibeSync: Instalar dependencias (mcp httpx)** — por si la auto-instalación falló.
- **VibeSync: Ver actualizaciones pendientes** — cambios remotos sostenidos por seguridad.

## Ajustes

- `vibesync.pythonPath` — Python para el conector (vacío = `python`/`python3` según el SO).
- `vibesync.autoInstallDeps` — instalar `mcp httpx` al unirte (por defecto sí).
- `vibesync.url` / `vibesync.bootstrapToken` — opcionales, para abrir el dashboard como host.

## Instalación

- **Sideload:** *Extensions → ⋯ → Install from VSIX…* (cualquier fork).
- **Tienda:** Open VSX (Antigravity/forks) y VS Code Marketplace — ver `PUBLISHING.md`.

---
Powered by VibeSync — creado originalmente por Angel Berrios. Licencia AGPLv3 + §7.
