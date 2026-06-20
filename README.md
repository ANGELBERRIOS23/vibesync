<div align="center">

# ◇ VibeSync

### La próxima era del vibecoding **en equipo** está aquí.

El plano de control para **flotas de agentes de IA** (Claude Code, Cursor, VS Code…)
trabajando los mismos repos a la vez — en tiempo real, sin pisarse, y en **tu** infraestructura.

![VibeSync — promo](docs/assets/vibesync-promo.gif)

<sub>▶ Video completo (15s, 720p): [`docs/assets/vibesync-promo.mp4`](docs/assets/vibesync-promo.mp4)</sub>

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-2dd4bf.svg)](LICENSE)
`FastAPI` · `WebSockets` · `MCP-native` · `Self-hosted` · `Trunk-Based`

</div>

> **Powered by VibeSync — creado originalmente por Angel Berrios.**
> https://github.com/ANGELBERRIOS23/vibesync — *(atribución obligatoria, ver [§ Atribución](#-atribución-obligatoria))*

---

## El salto

Los *harnesses* (Claude Code, openclaw, hermes…) resolvieron **"un agente que sí hace el trabajo"**.
Pero el cuello de botella ya se movió: de *"¿puede codear?"* a **"¿cómo corro 10 agentes —y mi equipo— sobre el mismo código sin que se peleen?"**.

Esa capa de **coordinación + seguridad + memoria** no existía como estándar abierto. Eso es VibeSync.

> Git dejó que los humanos colaboraran de forma asíncrona.
> **VibeSync deja que agentes y humanos colaboren en tiempo real.**
> Un harness es la cabina de *un* avión; VibeSync es la **torre de control** de todo el aeropuerto.
> No reemplaza a tu IDE — lo vuelve **multijugador**.

## ⚡ Empieza en 30 segundos — tu IDE es el cerebro (sin servidores)

```bash
pip install -e ".[mcp]"
cd tu-repo
vibesync-host
```

Eso es todo. `vibesync-host` genera secretos, detecta tu repo, lo registra, y te imprime:

```
Mission Control:  http://localhost:8000/?token=…
Conectar un IDE:  (snippet .mcp.json listo para pegar)
```

Abres esa URL y ves el **Mission Control** en vivo. No hay backend que desplegar: **el host eres tú** (compártelo por LAN o un túnel para tu equipo — como Live Share).

## ✨ Qué hace

| | Feature | Estado |
|---|---|---|
| 🛰️ | **Mission Control** — dashboard en vivo: agentes, colisiones, costo, decisiones pendientes | ✅ |
| 🖥️ | **Modo host-IDE** — un comando, cero config, sin servidor | ✅ |
| 🔗 | **Share link (1 clic)** — generas un link desde tu agente; el invitado lo abre, su IDE descarga el proyecto y queda listo (MCP ya cableado para mandar cambios) | ✅ |
| 🔄 | **Sync seguro en tiempo real** — tu copia local se actualiza sola desde Git, **sin pisar** tu trabajo | ✅ |
| 🔁 | **Sync EN VIVO de archivos** (estilo Live Share, cualquier IDE) — `vibesync-live`: lo que guardas se comparte solo; **fusión 3-way nivel GitHub** (nadie se sobrescribe) con modos `live`/`safe`/`manual` | ✅ |
| 💾 | **Persistencia** — proyectos, invites, tareas, aprobaciones e historial **sobreviven reinicios/redeploys** (snapshots atómicos + `data/` en volumen) | ✅ |
| 🔌 | **Unión auto-configurada** — el cliente baja proyecto + conector + daemon, **escribe solo la config MCP** del IDE (Antigravity/Cursor/VS Code) y hace **pull inicial** del estado | ✅ |
| 🗂️ | **Multi-proyecto** — un host orquesta varios repos; el admin los habilita (`POST /projects`) | ✅ |
| 🧩 | **Resolución de conflictos (MCP)** con **router dinámico de LLMs** — barato para lo simple, Claude para lo estructural | ✅ |
| 🛡️ | **Zero-Trust** — JWT efímeros, auditoría por-agente, sandbox de AST (anti-inyección) | ✅ |
| 🚦 | **Guardrails como código** — rutas protegidas que exigen aprobación humana, topes de gasto | ✅ |
| 💸 | **FinOps** — costo multi-modelo por proyecto, en vivo | ✅ |
| 📚 | **Memoria de equipo** — decisiones y convenciones que todo agente hereda | ✅ |
| ⚡ | **Webhooks** — entrada (GitHub/GitLab/Gitea) y salida enriquecida (n8n) | ✅ |
| 🔔 | **Avisos de colisión** directos al IDE de los devs | ✅ |
| 📲 | **Notificaciones a tu teléfono** (estilo openclaw) — Telegram/WhatsApp/webhook; el **admin comanda** al agente por chat, los *watchers* solo reciben | ✅ |
| 🎛️ | **Remote-control** — pide tareas por WhatsApp/Telegram/CLI; las ejecuta **cualquier harness** (Claude Code/Codex/Antigravity/openclaw), **con o sin IDE**, vía MCP | ✅ |
| 🔐 | **Aprobaciones HITL** — commits a rutas protegidas o con secretos se **retienen** y los apruebas/rechazas desde el chat (botones inline) | ✅ |
| 🕵️ | **Detección de secretos** — bloquea/retiene claves filtradas antes del push (sin IA) | ✅ |
| 🧯 | **Freno anti-loop · alertas de costo · política de modelo por proyecto · standup** | ✅ |
| 🌿 | **Git agnóstico** — push del código consolidado al tronco de GitHub/GitLab/Gitea | ✅ |
| 🧠 | **Núcleo sin IA, tipo git** — detección + **fusión 3-way determinista** + **tests en el loop**; la IA es **opcional** (refuerza conflictos difíciles) | ✅ |
| 🆓 | **Sin API key** — carril **local** (Ollama/LM Studio/LocalAI/OpenCode) gratis, o apaga la IA del todo (`VIBESYNC_AI_ENABLED=false`) | ✅ |
| 🧰 | **Multi-proveedor (1 sola setting)** — Kimi · DeepSeek · GLM · Gemini · OpenRouter · NVIDIA/Nemotron · Groq · OpenAI con solo poner la API key; + slot **custom** (MiMo/Trae/bridge) *on-your-own-risk* | ✅ |
| 🕸️ | **Grafo de contexto (memoria)** — mapa del proyecto (archivos·símbolos·notas·commits) → contexto compacto que **ahorra tokens**, visible en el dashboard | ✅ |
| 🎯 | **Contexto de push** — el agente sabe a dónde aterriza el push (host→Git vs nube central) vía `vibesync_context` | ✅ |
| 🤖 | **Agentes headless** — harnesses tipo openclaw/hermes se conectan **sin IDE** para construir/auditar; canal de hallazgos | ✅ |
| ⌨️ | **CLI** — `vibesync serve/host/login/status/share/history/undo/review`, con login fácil | ✅ |
| 🌐 | **CRDT multi-réplica** (LWW-Map) — varias réplicas, o un IDE offline, **convergen sin coordinación** | ✅ |
| ⏪ | **Time-travel / undo / revert** — historial con *agent-blame*; deshacer y volver a cualquier versión (API + MCP) | ✅ |
| 🧩 | **Extensión** (`extensions/vscode/`) — empaquetada (`.vsix`); unión por link 1-clic + auto-config MCP. Funciona en VS Code / Antigravity / Cursor / Windsurf / VSCodium | ✅ |
| 🖥️ | Co-edición char-level sin guardar (text-CRDT) · UI de time-travel · opción hosted gestionada | 🚧 |

## 🆚 vs. VS Code Live Share

VibeSync lleva el modelo *host/guest* de Live Share —pensado para 2-N **humanos**— a **flotas de agentes + devs**, multi-repo y self-hosted:

| Visual Studio Live Share (humanos) | VibeSync (agentes + humanos) |
|---|---|
| Un IDE hospeda, otros se unen por link | `vibesync-host`: tu IDE es el cerebro + token de unión ✅ |
| Co-edición en tiempo real | Árbol de estado + auto-pull seguro (nunca te pisa) ✅ |
| Nada de código en la nube (relay) | Self-hosted: tu infra, tus llaves de LLM ✅ |
| Roles y permisos, invitados read-only | Zero-Trust (host/guest) + guardrails como código ✅ |
| Seguir a un participante | Seguir el stream de un agente 🚧 |
| Terminal y servidores compartidos | 🚧 roadmap |
| Pensado para una sesión de humanos | Pensado para **flotas** de agentes + equipo, multi-repo ✅ |

## 🧠 Cómo funciona

```
 IDEs locales (Cursor/Claude Code + conector MCP)
        │  WebSocket (JWT efímero) · MCP
        ▼
 ┌──────────────────────────────────────────────────────────┐
 │  VibeSync — el cerebro (tu host o Easypanel)               │
 │   Árbol de Estado · Sandbox AST · Router LLM · Guardrails  │
 │   Resolución de colisiones · FinOps · Memoria · Auditoría  │
 └───────────────┬───────────────────────────┬──────────────┘
        push consolidado                 webhooks enriquecidos
                 ▼                               ▼
        Git (GitHub/GitLab/Gitea)            n8n / Slack / CI
```

Detalle en [`docs/architecture.md`](docs/architecture.md). El bucle de sync en tiempo real: [`docs/auto-sync.md`](docs/auto-sync.md).

## 🔌 Conecta tu IDE (Claude Code, Cursor)

VibeSync es **MCP-native**. El conector `vibesync-mcp` es un *tubo tonto*: la lógica vive en el servidor, así que **actualizas una vez y todos los IDEs quedan al día**. Guía con `.mcp.json` para Claude Code y Cursor en [`docs/ide-integration.md`](docs/ide-integration.md).

El auto-pull corre como **automatización (sin gastar tokens)**; el agente solo consulta lo pendiente bajo demanda (`vibesync_pending_sync`). Si una actualización podría romper tu trabajo local, **no la aplica**: la sostiene y la escala.

## 🧰 Modelos y proveedores (pon la key y listo)

Un solo conector OpenAI-compat cubre a casi todos: **activar = poner la API key**. El router elige por costo·latencia·severidad y prefiere lo gratis/barato.

| Proveedor | Variable (key) | Default de modelo | Notas |
|---|---|---|---|
| **Local** (Ollama/LM Studio/LocalAI/OpenCode) | `VIBESYNC_LOCAL_BASE_URL` | `llama3.1` | **gratis**, sin key, prioritario |
| Kimi / Moonshot | `VIBESYNC_KIMI_API_KEY` | `moonshot-v1-8k` | |
| DeepSeek | `VIBESYNC_DEEPSEEK_API_KEY` | `deepseek-chat` | |
| GLM / Zhipu | `VIBESYNC_GLM_API_KEY` | `glm-4-flash` | |
| Gemini | `VIBESYNC_GEMINI_API_KEY` | `gemini-1.5-flash` | endpoint OpenAI-compat |
| OpenRouter | `VIBESYNC_OPENROUTER_API_KEY` | `openai/gpt-4o-mini` | agrega cientos de modelos |
| NVIDIA NIM / Nemotron | `VIBESYNC_NVIDIA_API_KEY` | `…nemotron-70b-instruct` | |
| Groq | `VIBESYNC_GROQ_API_KEY` | `llama-3.3-70b-versatile` | ultra rápido |
| OpenAI | `VIBESYNC_OPENAI_API_KEY` | `gpt-4o-mini` | |
| Claude (carril severo) | `VIBESYNC_ANTHROPIC_API_KEY` | `claude-opus-4-8` | SDK oficial |
| **Custom** (MiMo, Trae, tu bridge) | `VIBESYNC_CUSTOM_BASE_URL` + `VIBESYNC_ALLOW_RISKY_AUTH=true` | `default` | *on-your-own-risk* (ToS) |

> **¿Suscripción (Claude Pro/Codex) como API?** No la implementamos: reutilizar credenciales de suscripción suele **violar el ToS** del proveedor. La vía correcta es **delegar a tu cliente oficial ya logueado** (Claude Code/OpenCode) por MCP. Detalle honesto en [`docs/auth-and-models.md`](docs/auth-and-models.md).

## 📲 Notificaciones (estilo openclaw) — y comandar al agente por chat

El agente central avisa a tu teléfono y, si eres **admin**, le das órdenes por chat. El **Host** decide a quién avisar y quién puede comandar:

```bash
# El host registra destinatarios (rol admin = recibe Y comanda; watcher = solo recibe)
vibesync recipient-add telegram 12345678 --role admin --label "yo"
vibesync recipient-add telegram -100222333 --role watcher --label "equipo"
vibesync notify "🚀 Deploy listo"          # prueba de canales
```

* **Telegram** (oficial) y **WhatsApp Cloud API** (oficial) de fábrica. Para WhatsApp **no oficial** (openwa) corre tu puente y regístralo como destinatario `webhook` (*on-your-own-risk*).
* Comandos de admin (solo lectura): `/status`, `/projects`, `/pending`, `/reviews`, `/help`. El webhook entrante de Telegram se verifica con un **secret token**; los comandos solo los acepta de un **chat admin** registrado.
* Guía completa: [`docs/messaging.md`](docs/messaging.md).

## 🎛️ Remote-control — maneja a tus agentes desde el teléfono

Como el *remote control* de Claude (el móvil es la ventana; la ejecución vive en un worker), pero **agnóstico de IDE y de harness**. Le pides cosas por chat y las ejecuta Claude Code, Codex, un agente de **Antigravity**, openclaw o tu script — **con o sin VS Code**, todos acoplados por **MCP**.

```
WhatsApp: "agrega login OAuth a repo-frontend"
   → VibeSync crea una Tarea → un worker la reclama y trabaja
   → te reporta avance al chat
   → ¿toca rutas protegidas o trae un secreto? 🔐 te llega con botones Aprobar/Rechazar
   → al aprobar, push al trunk
```

* **Pides/diriges:** texto libre por chat, `vibesync ask "…"`, o tool `vibesync_task_create`. Más texto = *steering* de la tarea viva.
* **Aprobaciones (HITL):** botones inline en Telegram, o `/approve <id>` · `/reject <id>` (WhatsApp/CLI). Lo sensible nunca se hace push sin tu visto bueno.
* **Acopla cualquiera:** copia [`examples/worker_agent.py`](examples/worker_agent.py) y reemplaza `run_harness()` por tu agente. Guía + tabla de acoplamiento (Claude Code/Codex/Antigravity/ACP): [`docs/remote-control.md`](docs/remote-control.md).

## 🔁 Sync en vivo (estilo Live Share, en cualquier IDE)

El daemon **`vibesync-live`** observa tu carpeta: lo que guardas se comparte solo y los cambios de los demás aparecen al instante — sin importar el IDE. **No es Google Docs:** es **nivel GitHub**, así que dos personas editando el mismo archivo **no se sobrescriben**.

- **Fusión 3-way automática** cuando editan partes distintas (ambos cambios sobreviven).
- **Marcadores de conflicto** (`<<<<<<< local / ======= / >>>>>>> remoto`) cuando chocan en la misma línea — nada se pierde.
- **Modos:** `live` (auto), `safe` (no toca tus ediciones locales), `manual` (solo recibe; tú commiteas con el agente). Lo elige el agente/usuario con `VIBESYNC_SYNC_MODE`.
- **Pull inicial:** al conectarse trae el estado que ya existe (no solo cambios futuros).

```bash
pip install httpx websockets
cd tu-proyecto && python vibesync_live.py     # déjalo corriendo
```

La **unión por link** baja el proyecto + el daemon + el conector y **auto-configura el MCP** de tu IDE — sin copiar nada a mano. Detalle: [`docs/remote-control.md`](docs/remote-control.md).

## 🧪 Pruébalo en vivo (sin red ni GitHub)

```bash
pytest -q                       # suite (sandbox, router, JWT, pipeline, config)
bash scripts/local_smoke.sh     # servidor real: HTTP + WebSocket
bash scripts/demo_autopull.sh   # auto-pull en tiempo real + el caso "no me rompas nada"
python scripts/make_promo.py    # regenera el GIF de Mission Control
```

## ☁️ Despliegue

Trae `Dockerfile`, `.dockerignore` y `docker-compose.yml`. Guía paso a paso para **Easypanel** (WebSocket vía Traefik, volumen de auditoría, variables) en [`docs/deploy-easypanel.md`](docs/deploy-easypanel.md).

```bash
docker compose up --build
```

## 🗂️ Estructura

```
src/vibesync/
├── host.py            # modo host-IDE (vibesync-host [--tunnel])
├── sync_client.py     # daemon de auto-pull seguro (vibesync-sync)
├── live_sync.py       # daemon de sync EN VIVO + fusión 3-way (vibesync-live)
├── tunnel.py          # túnel Cloudflare integrado (URL pública auto)
├── main.py            # ensamblado FastAPI
├── core/              # árbol de estado versionado + persistence (snapshots)
├── api/               # ws.py + routes/ (dashboard, metrics, memory, sync, projects, webhooks…)
├── routing/           # router dinámico + presets + provider OpenAI-compat (kimi/glm/gemini/openrouter/nvidia/groq/openai/local/custom)
├── conflict/          # clasificador + resolver
├── projects/          # multi-proyecto + registro
├── git/               # base + github/gitlab/gitea + mirror (auto-pull)
├── security/          # sandbox AST + auditoría
├── crdt/              # LWW-Map CRDT + replicación multi-nodo
├── verify/            # verificación con tests en el loop
├── notify/            # mensajería Telegram/WhatsApp/webhook + comandos de admin (roles)
├── remote/            # remote-control: tareas + aprobaciones (HITL) + steering por chat
├── policy.py · finops.py · memory.py · history.py (time-travel) · events/ · mcp/
docs/ · scripts/ · tests/ · skills/vibesync/ · extensions/vscode/ (.vsix)
docs/ · scripts/ · tests/ · extensions/vscode/
```

## 🛡️ Atribución obligatoria

VibeSync usa **GNU AGPLv3** con **Términos Adicionales de la Sección 7** (ver [`LICENSE`](LICENSE)). En claro:

> Eres libre de usar, modificar, bifurcar y desplegar VibeSync —incluso como **SaaS comercial**— con dos condiciones:
> 1. **Reciprocidad de red (§13):** si lo ofreces por red, publica el código fuente de tu versión (ya tienes `GET /source`).
> 2. **Atribución visible (§7(b)):** conserva, visible y sin alterar, *"Powered by VibeSync — creado originalmente por Angel Berrios"* en el código, en las pantallas *About/Créditos* y en los avisos del programa en ejecución.

Esto es legalmente válido porque la AGPLv3 **§7(b)** permite exigir la preservación de la atribución (no es una "restricción extra" prohibida). El creador conserva el copyright. *No es asesoría legal.*

## Licencia

[GNU AGPLv3](LICENSE) **+ Términos Adicionales §7**. Copyright © 2026 Angel Berrios.
