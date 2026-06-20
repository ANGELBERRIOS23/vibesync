# Publicar la extensión VibeSync — oficial y sideload

La extensión es **autónoma**: al unirse por link baja el proyecto + el conector
(`vibesync_mcp.py`), instala `mcp httpx` y escribe la config MCP según el IDE
(Antigravity / Cursor / VS Code / Windsurf / VSCodium). No requiere el paquete
`vibesync` instalado.

## 0) Compilar y empacar (genera el `.vsix`)
```bash
cd extensions/vscode
npm install
npm run compile
npm run package      # → vibesync-0.1.0.vsix
```

## A) Sin tienda — sideload (para probar YA, cualquier fork)
Funciona en VS Code, **Antigravity**, Cursor, Windsurf, VSCodium:
- UI: *Extensions → ⋯ (arriba a la derecha) → Install from VSIX…* → elige el `.vsix`.
- CLI (si tienes el binario del IDE en PATH): `code --install-extension vibesync-0.1.0.vsix`
  (Antigravity suele exponer su propio binario; o usa la UI.)

## B) Open VSX — la tienda de los forks (Antigravity / Cursor / Windsurf / VSCodium)
Es la que importa para Antigravity (el Marketplace de Microsoft no aplica a forks).
1. Crea cuenta en https://open-vsx.org (login con GitHub) y un **Access Token**.
2. Reclama tu namespace `angelberrios` (una vez):
   ```bash
   npx ovsx create-namespace angelberrios -p <TOKEN>
   ```
3. Publica:
   ```bash
   OVSX_PAT=<TOKEN> npm run publish:ovsx
   ```
Queda disponible en minutos; los forks lo verán en su buscador de extensiones.

## C) VS Code Marketplace (Microsoft) — solo VS Code oficial
1. Crea un **publisher** en https://marketplace.visualstudio.com/manage y un
   **Personal Access Token** en Azure DevOps (scope: *Marketplace → Manage*).
2. Publica:
   ```bash
   npx vsce login angelberrios     # pega el PAT
   npm run publish:vsce
   ```
Escaneo automático; vive en minutos. No hay revisión humana tipo App Store.

## Notas
- Sube `version` en `package.json` antes de cada publish.
- El `icon.png` y el `repository` ya están configurados (requeridos por las tiendas).
- Una vez publicada en Open VSX, el botón "Abrir en …" del link de invitación
  ofrecerá instalarla con 1 clic en los forks compatibles.
