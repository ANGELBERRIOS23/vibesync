# Arquitectura de VibeSync

VibeSync es un orquestador de agentes de IA con dos sombreros: un **Headless
Cloud IDE** (mantiene el estado del workspace y lo sincroniza) y un **Agentic
VCS** (recibe intenciones, resuelve colisiones y consolida en el tronco).

## Principio rector: planificar contra estado fresco

Los agentes locales (Claude Code, Cursor, …) **no escriben en disco a ciegas**.
El contrato es:

1. El agente se conecta por WebSocket y recibe de inmediato el **Árbol de
   Estado** vigente (`snapshot`).
2. Antes de tocar disco, declara un **Intent** (`reserve` / `propose` /
   `commit`).
3. El servidor valida el Intent contra el árbol (control de concurrencia
   **optimista** vía `base_hash` + versión raíz monotónica) y responde con la
   resolución. Solo entonces el agente actúa con seguridad.

## Componentes y responsabilidades

### 1. Árbol de Estado — `core/state_tree.py`
Estructura en memoria, versionada y segura para asyncio. Cada mutación
incrementa una **versión raíz** (estilo Lamport). Detecta *staleness* (el
`base_hash` del agente ya no coincide) y gestiona **locks** con TTL para reserva
optimista de rutas. Para multi-réplica, respaldar esta misma API con
Redis/Postgres.

### 2. Sincronización WebSocket — `sync/`, `api/ws.py`
`ConnectionManager` agrupa conexiones por `session_id` y difunde
`state_update` + `snapshot` fresco a todos los agentes de la sesión cuando el
árbol avanza. El handshake exige un JWT válido (Zero-Trust) antes de aceptar.

### 3. Servidor MCP — `mcp/server.py`
`IntentProcessor` es el cerebro. Por cada Intent de cambio ejecuta, en orden:
**sandbox de AST → análisis del árbol → clasificación → enrutado de LLM →
resolución → emisión de eventos → auditoría → (commit) aplicación + push**.

### 4. Clasificador + Router — `conflict/`, `routing/`
- `ConflictClassifier` produce un *score* de complejidad (0–1) y una severidad
  discreta. Las **señales estructurales** (cambios en `def`/`class`/`import` de
  nivel superior) pesan fuerte: son las colisiones que justifican el modelo
  caro.
- `LLMRouter` + `CostModel` eligen el proveedor combinando **tier requerido por
  severidad**, **costo por token** y **latencia**:
  - `trivial` → *fast-path* sin LLM.
  - `simple` → MiniMax (tier 1).
  - `moderate` → DeepSeek (tier 2).
  - `severe` → **Claude `claude-opus-4-8`** (tier 3, *adaptive thinking*).
  Entre candidatos elegibles se minimiza el costo respetando el SLA de latencia.

### 5. Resolver — `conflict/resolver.py`
Traduce el reporte a una `Resolution`: `accept` (sin conflicto), `rebase`
(trivial, sin LLM), o delega al LLM elegido para `merge`/`rebase`/`reject`. Las
colisiones severas con baja confianza se **escalan** a un humano.

### 6. Seguridad — `auth/`, `security/`
- **JWT** (`auth/jwt.py`): tokens de Host (con *bootstrap token* fuera de banda)
  y **Guests efímeros** atados a sesión + Host emisor.
- **Middleware** (`auth/middleware.py`): valida Bearer en rutas HTTP; expone
  rutas públicas (`/health`, `/source`, `/auth/host`).
- **Sandbox de AST** (`security/ast_sandbox.py`): parsea (nunca ejecuta) el
  código propuesto; bloquea llamadas peligrosas y **dependencias no
  autorizadas** comparando los imports de nivel superior contra una allowlist.
- **Auditoría** (`security/audit.py`): cada intento queda trazado en JSONL —
  quién, qué rutas, cuándo y resultado.

### 7. Eventos + Webhooks — `events/`
`EventDispatcher` desacopla emisión (camino crítico) de entrega (cola en
background). `WebhookSender` firma con HMAC-SHA256 y reintenta con backoff. Ver
[`webhooks.md`](webhooks.md).

### 8. Git agnóstico — `git/`
`GitProvider` abstrae el push **directo al tronco** sin ramas locales:
- **GitHub**: Git Data API (blobs → tree → commit → mover ref).
- **GitLab**: API de commits multi-archivo (`actions[]`).
- **Gitea**: API de contents en lote (base64).

## Puntos de extensión

- **Nuevo proveedor de LLM**: implementa `routing/providers/base.LLMProvider` y
  regístralo en `LLMRouter.from_settings` con su perfil de costo.
- **Nuevo backend Git**: implementa `git/base.GitProvider`.
- **Nuevos eventos**: añade un `EventType` y emítelo desde `IntentProcessor`.
- **Persistencia distribuida**: sustituye el almacén en memoria de `StateTree`
  conservando su interfaz `async`.

## ¿FastAPI sigue siendo lo correcto? (la pregunta de escala)

Respuesta corta y honesta: **sí, FastAPI/Python es la elección de un experto en IA
para este plano de control — no la cambies por el lenguaje.** Casi todo el
ecosistema de IA (SDKs de Anthropic/OpenAI, **MCP**, tokenizers, frameworks de
agentes) es Python-first; reescribir el orquestador en Go/Rust *restaría*
credibilidad y velocidad de integración, no al revés. Lo que delata a "alguien que
no sabe" **no es el lenguaje, es el estado en memoria**. Eso es lo que conviene
evolucionar:

| Hoy (en memoria, 1 proceso) | A escala (lo que haría un arquitecto senior) |
|---|---|
| `StateStore`, `ApprovalStore`, `TaskStore`, `HistoryStore`, CRDT, invites | **Postgres** (estado durable, auditoría, historial) |
| locks, rate-limit, fan-out WS/eventos in-process | **Redis** (locks, pub/sub entre réplicas, rate-limit, cache) |
| cola del dispatcher + auto-pull en proceso | **cola/worker** real (Arq/RQ/Celery o NATS) — y *es* la cola del remote-control |
| memoria/grafo en JSONL | **Postgres + pgvector** (memoria + embeddings) |
| 1 réplica | N réplicas FastAPI tras un gateway; WS con sticky sessions o gateway dedicado |

Dónde **sí** gana otro lenguaje: un **sidecar** puntual, no una reescritura — p. ej.
un **gateway WebSocket en Go/Rust** si algún día tienes 100k+ agentes conectados, o
el motor de merge determinista como binario. El "cerebro" sigue en Python.

Extras que suman credibilidad de infra-IA: **OpenTelemetry** (trazas), salidas
estructuradas (`messages.parse`) y mantener **MCP** como columna de integración.
Despliegue: contenedores en Easypanel/K8s.

**Conclusión:** mantén FastAPI; el salto "perfecto" es **Postgres + Redis + worker
de cola + pgvector** (y un gateway Go/Rust solo si la concurrencia lo exige). Es un
refactor de la capa de estado, no del lenguaje — conservando las interfaces `async`
actuales.
