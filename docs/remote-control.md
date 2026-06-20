# Remote-control: maneja a tus agentes desde cualquier lado

Como el *remote control* de Claude Code (el móvil es una ventana; la ejecución
sigue en un worker), pero **agnóstico de transporte y de IDE**: pides cosas desde
**WhatsApp/Telegram/CLI**, y las ejecuta el harness que tú quieras —con o sin IDE.

```
  Tú (WhatsApp/Telegram/CLI/dashboard)
        │  texto: "agrega login OAuth a repo-frontend"
        ▼
  VibeSync  ──crea Tarea──▶ cola por proyecto
        ▲                        │ claim
        │ avance + aprobaciones  ▼
        └──────────────  Worker (Claude Code / Codex / Antigravity / openclaw / tu script)
                                 │ propone cambios
                                 ▼
                    sandbox → fusión 3-way → ¿toca algo sensible?
                                 │ sí → 🔐 te pide aprobación en el chat
                                 ▼ no
                              push al trunk
```

La ejecución vive en el **worker**; VibeSync es la capa de coordinación. Por eso
funciona **sin VS Code**: el worker puede ser headless.

## El flujo en 4 pasos

1. **Pides** (texto libre por chat, o `vibesync ask "…"`, o tool `vibesync_task_create`).
   VibeSync crea una **Tarea** en la cola del proyecto.
2. **Un worker la reclama** (`vibesync_task_claim` / `POST /tasks/claim-next`) y la
   ejecuta con su harness.
3. **Reporta avance** (`vibesync_task_progress`) → te llega al chat en vivo.
4. **Entrega cambios** vía un commit normal. Si toca **rutas protegidas** o trae un
   **posible secreto**, se **retiene** y te llega un 🔐 con botones **Aprobar/Rechazar**
   (Telegram) o `/approve <id>` · `/reject <id>` (WhatsApp/CLI). Solo entonces se
   hace push.

**Dirigir (steering):** mientras la tarea vive, cualquier texto que mandes se
añade al hilo; el worker lo recoge. "mejor usa Google OAuth", "ponle tests", etc.

## Acoplar cualquier harness (la clave: **MCP**)

Investigamos cómo funcionan hoy y **todos** hablan MCP — ese es el enchufe común:

| Software | Cómo se acopla a VibeSync | IDE necesario |
|---|---|---|
| **Claude Code** | Conector MCP (`vibesync-mcp`) en `.mcp.json`; o su *remote control* propio para el móvil + VibeSync para el equipo | no (corre headless con `-p`) |
| **Codex** (CLI/cloud) | Soporta MCP en ambos sentidos (cliente y servidor); añade `vibesync-mcp` como server | no |
| **Google Antigravity** | Agente-first (fork de VS Code, Gemini 3) con **Agent Manager** + CLI; **soporta MCP** → registra `vibesync-mcp` | no (su builder es chat-first) |
| **openclaw / hermes** | Loop autónomo headless → usa el worker HTTP ([`examples/worker_agent.py`](../examples/worker_agent.py)) o MCP | no |
| **Tu script** | Copia `examples/worker_agent.py` y reemplaza `run_harness()` | no |

> **Sin IDE, solo chat:** la app de Claude (función *code*), Antigravity (chat) o
> Codex no necesitan editor. Como worker, basta que reclamen tareas y reporten por
> HTTP/MCP. Tú hablas por WhatsApp; ellos ejecutan.

### Tools MCP relevantes
- **Worker:** `vibesync_task_claim`, `vibesync_task_progress`, `vibesync_commit`.
- **Admin (con `VIBESYNC_AS_HOST=true`):** `vibesync_task_create`, `vibesync_tasks`,
  `vibesync_approvals`, `vibesync_approve`, `vibesync_reject`, `vibesync_notify`.

## Protocolo de worker (HTTP, si no usas MCP)

| Método | Ruta | Quién |
|---|---|---|
| `POST` | `/tasks/claim-next` `{project_id?}` | worker (cualquier token) |
| `POST` | `/tasks/{id}/progress` `{text, status?, result?}` | worker |
| `POST` | `/intents` (commit) | worker (pasa por aprobación) |
| `POST` | `/tasks` `{instruction}` · `/tasks/{id}/messages` | admin/host |
| `GET`  | `/approvals` · `POST /approvals/{id}/decide` | admin/host |

## Sobre ACP (Agent Client Protocol)

Mientras **MCP** estandariza *las herramientas/datos que un agente usa*, **ACP**
(de Zed, abierto, JSON-RPC) estandariza *dónde vive el agente dentro del editor*.
Son complementarios. VibeSync se apoya hoy en **MCP** (lo soportan Claude Code,
Codex y Antigravity); un adaptador **ACP** que exponga las tareas de VibeSync a
editores compatibles (Zed, JetBrains, Kiro) es un siguiente paso natural del roadmap.

## Seguridad

Todo el remote-control hereda el Zero-Trust de VibeSync: gestión host-only,
comandos solo de **admins** verificados, secreto del webhook en tiempo constante,
aprobación humana para lo sensible, freno anti-loop y nunca exponer tokens.
Detalle de canales y verificación en [`docs/messaging.md`](messaging.md).
