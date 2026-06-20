# Ejemplos — agentes headless (sin IDE)

VibeSync no necesita un IDE: **cualquier harness autónomo** (openclaw, hermes, un
script propio) se conecta solo con **HTTP + un token** y colabora en el proyecto.
Varios agentes pueden trabajar en paralelo, coordinados por el núcleo central
(que detecta y fusiona colisiones de forma determinista, ver
[`docs/architecture.md`](../docs/architecture.md)).

| Ejemplo | Qué hace |
|---------|----------|
| [`headless_agent.py`](headless_agent.py) | Agente autónomo: lee contexto/estado y consolida cambios. |
| [`auditor_agent.py`](auditor_agent.py) | Agente de auditoría/seguridad: lee estado/historial y publica hallazgos. |

Solo usan la stdlib (`urllib`) — cero dependencias, para correr en cualquier harness.

```bash
# con un token de invitado:
VIBESYNC_URL=http://localhost:8000 VIBESYNC_GUEST_TOKEN=<token> python examples/headless_agent.py

# o uniéndose por un share link (lo canjea headless, igual que la extensión):
VIBESYNC_JOIN_URL=https://tu-host/join/<code> python examples/auditor_agent.py
```

El token se obtiene de un **share link** (`/join/<code>/accept`) o emitiendo un
invitado desde el Host. Cada agente queda identificado en la auditoría
(*agent-blame*) y respeta los guardrails y el contexto de push del proyecto
(`GET /context`).
