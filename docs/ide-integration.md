# Integración con IDEs (Claude Code, Cursor, …) vía MCP

VibeSync se conecta a los IDEs como **servidor MCP**. El paquete incluye un
**conector stdio** (`vibesync-mcp`) que el IDE lanza como subproceso y que actúa
como *proxy delgado* hacia el backend: expone herramientas MCP y reenvía cada
llamada a la API de VibeSync. Probado de extremo a extremo sobre el protocolo
MCP real (ver `scripts/` y la suite).

## Por qué "siempre actualizado" (tu pregunta)

Hay tres capas que mantienen al IDE al día, y la clave es que **el conector es
un tubo tonto**:

1. **Lógica centralizada en el servidor.** El conector no contiene
   clasificación, enrutado de LLM, sandbox ni resolución — todo eso vive en
   VibeSync. **Actualizas el servidor una vez y todos los IDEs quedan al día**
   sin reinstalar nada en cada máquina.
2. **Estado siempre fresco.** La herramienta `vibesync_sync` devuelve el Árbol
   de Estado vigente; el IDE planifica contra estado actual antes de tocar disco.
3. **Conector auto-actualizable.** Lanzándolo con `uvx … @latest` (abajo), el
   IDE toma la última versión publicada del conector en cada arranque.

## Herramientas MCP expuestas

| Herramienta | Qué hace |
|-------------|----------|
| `vibesync_status` | Estado del servidor + versión del árbol. |
| `vibesync_sync` | Snapshot del Árbol de Estado (llámalo antes de escribir en disco). |
| `vibesync_reserve` | Reserva (bloquea) rutas para edición exclusiva. |
| `vibesync_propose` | Propone cambios → reporte de conflicto + resolución (pre-vuelo). |
| `vibesync_commit` | Consolida cambios y (si hay Git) hace push al tronco. |
| `vibesync_release` | Libera rutas reservadas. |
| `vibesync_audit` | Auditoría reciente de la sesión. |

## Instalación

```bash
# Local / self-host (desde el repo):
pip install -e ".[mcp]"        # deja disponible el comando `vibesync-mcp`

# Cuando esté publicado en PyPI — "siempre la última" vía uvx (sin instalar):
uvx --from "vibesync[mcp]" vibesync-mcp
```

> Mientras no esté en PyPI, usa `pip install -e ".[mcp]"` (o apunta `uvx --from`
> a la ruta local del repo). El modelo "siempre actualizado" principal —lógica
> en el servidor— funciona igual desde el primer día.

## Configurar en Claude Code

Vía CLI (recomendado):

```bash
claude mcp add vibesync \
  --env VIBESYNC_URL=https://vibesync.tu-dominio \
  --env VIBESYNC_HOST_BOOTSTRAP_TOKEN=<tu-bootstrap> \
  --env VIBESYNC_SESSION_ID=mi-sesion \
  --env VIBESYNC_AGENT_KIND=claude-code \
  -- vibesync-mcp
```

O un `.mcp.json` en la raíz del proyecto (compartible con el equipo):

```json
{
  "mcpServers": {
    "vibesync": {
      "command": "vibesync-mcp",
      "env": {
        "VIBESYNC_URL": "https://vibesync.tu-dominio",
        "VIBESYNC_HOST_BOOTSTRAP_TOKEN": "<tu-bootstrap>",
        "VIBESYNC_SESSION_ID": "mi-sesion",
        "VIBESYNC_AGENT_KIND": "claude-code"
      }
    }
  }
}
```

Para la variante "siempre última" con uvx, cambia `command`/`args` por:

```json
"command": "uvx",
"args": ["--from", "vibesync[mcp]", "vibesync-mcp"],
```

## Configurar en Cursor

Edita `~/.cursor/mcp.json` (global) o `.cursor/mcp.json` (por proyecto) con la
misma forma `mcpServers` del ejemplo anterior. Cursor lanzará `vibesync-mcp` y
descubrirá las herramientas automáticamente.

## Autenticación

- **Recomendado (mínimo privilegio):** pasa un `VIBESYNC_GUEST_TOKEN` ya emitido
  (efímero) en vez del bootstrap. El conector lo usa tal cual.
- **Auto-provisión:** con `VIBESYNC_HOST_BOOTSTRAP_TOKEN`, el conector llama a
  `/auth/host` → `/auth/guest` y obtiene un invitado por sí mismo. Cada IDE
  obtiene su propia identidad de invitado → la auditoría sigue siendo por-agente.
- El conector reintenta una vez ante un 401 (token expirado) re-provisionando.

## Verificación

En el IDE, pídele al agente: *"usa vibesync_status"* y luego *"sincroniza el
estado con vibesync_sync"*. Deberías ver el estado del servidor y el snapshot
del árbol. Para una verificación sin IDE, `bash scripts/local_smoke.sh` ejercita
el backend, y la suite incluye una prueba del conector sobre el protocolo MCP.

## Compartir un proyecto con un link (estilo Live Share)

Para invitar a alguien a colaborar **sin que configure nada**:

1. **Generas el link** desde tu agente (tool MCP `vibesync_share`) o por API:
   ```bash
   curl -s -X POST "$VIBESYNC_URL/share?ttl_hours=24" -H "authorization: Bearer $TOKEN"
   # → { "join_url": "https://tu-host/join/<code>", "vscode_uri": "vscode://angelberrios.vibesync/join?...", ... }
   ```
2. **Le pasas el `join_url`.** La persona lo abre:
   - Con la **extensión instalada** → su IDE canjea el código, **descarga el
     proyecto** (clona el repo o baja el `/archive`), lo abre, escribe `.mcp.json`
     y arranca el auto-sync. Listo para mandar cambios.
   - **Sin la extensión** → la página la ofrece (Open VSX / Marketplace), o puede
     unirse por terminal con el comando que muestra la misma página.

El código de invitación es efímero (expira, usos limitados) y al canjearlo se
emite un **token de invitado con scope al proyecto** — el invitado nunca toca
secretos del Host. Requiere que `VIBESYNC_PUBLIC_URL` sea una URL alcanzable
(LAN, túnel o el dominio del despliegue).

## Alternativa: MCP remoto (zero-install) — en el roadmap

Para IDEs que soporten servidores MCP **remotos por HTTP**, VibeSync podrá
exponer `/mcp` directamente en el backend desplegado; el IDE solo guardaría la
URL y, al actualizar el servidor, todos quedarían al día sin conector local.
Hoy el camino soportado y probado es el conector stdio descrito arriba (que
preserva la identidad por-agente para la auditoría Zero-Trust).
