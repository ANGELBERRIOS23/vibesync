# Webhooks de VibeSync — diseño del payload

El motor de eventos ([`events/`](../src/vibesync/events)) emite webhooks
**asíncronos, firmados y enriquecidos** cuando ocurre una colisión o se detecta
un comportamiento anómalo. Están diseñados para ser consumidos por plataformas
de automatización visual (**n8n**, Make, Zapier): un discriminador `event` de
nivel superior para ramificar el flujo, y un bloque `data` autocontenido con
todo el contexto del error — sin necesidad de llamadas extra a la API.

## Cabeceras de entrega

Cada POST incluye:

| Cabecera | Descripción |
|----------|-------------|
| `Content-Type` | `application/json` |
| `X-VibeSync-Event` | Tipo de evento (atajo para enrutar en n8n sin parsear el cuerpo). |
| `X-VibeSync-Delivery` | ID único de entrega; **estable entre reintentos** → usar para *dedupe*. |
| `X-VibeSync-Timestamp` | Epoch en segundos. Rechaza entregas con desfase > 5 min (anti-replay). |
| `X-VibeSync-Signature` | `sha256=<hmac-hex>` de `"{timestamp}.{cuerpo-crudo}"` con tu `WEBHOOK_SIGNING_SECRET`. |

> Verifica la firma contra el **cuerpo crudo en bytes**: cualquier
> re-serialización del JSON (p. ej. `flask.get_json()`) cambia los bytes y
> rompe el HMAC.

## Sobre (envelope) común

```jsonc
{
  "id": "evt_9f2c1a7b…",          // id único del evento
  "type": "event",
  "api_version": "2026-06-01",
  "event": "collision.detected",   // discriminador → ramifica aquí en n8n
  "created_at": "2026-06-17T15:04:22.512Z",  // instante del HECHO (no del envío)
  "source": "vibesync",
  "environment": "prod",
  "data": { /* específico del evento — ver abajo */ }
}
```

Tipos de `event` emitidos: `collision.detected`, `collision.resolved`,
`anomaly.detected`, `sandbox.rejected`, `intent.committed`, `git.push_completed`.

## `collision.detected` — payload completo

`data` es un **`CollisionContext`** con todo lo necesario para decidir un flujo
de automatización (alertar, abrir ticket, pausar al agente, escalar a un humano):

```jsonc
{
  "id": "evt_9f2c1a7b4d3e",
  "type": "event",
  "api_version": "2026-06-01",
  "event": "collision.detected",
  "created_at": "2026-06-17T15:04:22.512Z",
  "source": "vibesync",
  "environment": "prod",
  "data": {
    "intent_id": "i-7c12",
    "severity": "severe",               // none|trivial|simple|moderate|severe
    "complexity_score": 0.82,            // 0.0 – 1.0 (clasificador)
    "conflicting_paths": ["src/core/auth.py", "src/core/state_tree.py"],
    "stale_paths": ["src/core/auth.py"],
    "locked_paths": ["src/core/state_tree.py"],
    "structural_signals": [              // por qué se consideró severo
      "src/core/auth.py: class TokenManager",
      "src/core/auth.py: cambio de imports"
    ],
    "base_version": 41,                  // versión sobre la que planificó el agente
    "current_version": 44,               // versión vigente del árbol
    "actor": {
      "subject": "guest:claude-code-7f3a",
      "role": "guest",
      "agent_kind": "claude-code",
      "session_id": "sess-amber-42"
    },
    "resolved_by_model": null,           // aún no resuelto en este evento
    "resolution_strategy": null,
    "human_intervention_required": false,
    "detail": "2 ruta(s) en conflicto, 2 señal(es) estructural(es), ~63 LOC afectadas."
  }
}
```

## `collision.resolved` — tras decidir

Mismo `CollisionContext`, ahora con la decisión del router/resolver rellenada:

```jsonc
{
  "event": "collision.resolved",
  "created_at": "2026-06-17T15:04:25.880Z",
  "data": {
    "intent_id": "i-7c12",
    "severity": "severe",
    "complexity_score": 0.82,
    "conflicting_paths": ["src/core/auth.py", "src/core/state_tree.py"],
    "structural_signals": ["src/core/auth.py: class TokenManager"],
    "base_version": 41,
    "current_version": 44,
    "actor": { "subject": "guest:claude-code-7f3a", "role": "guest",
               "agent_kind": "claude-code", "session_id": "sess-amber-42" },
    "resolved_by_model": "claude-opus-4-8",  // severo → se reservó Claude
    "resolution_strategy": "merge",          // accept|rebase|merge|reject|escalate
    "human_intervention_required": false,
    "detail": "Fusión asistida por LLM de regiones solapadas en auth.py."
  }
}
```

## `anomaly.detected` / `sandbox.rejected` — payload de anomalía

`data` es un **`AnomalyContext`** (p. ej. el sandbox bloqueó un import no
autorizado o una llamada peligrosa):

```jsonc
{
  "event": "sandbox.rejected",
  "created_at": "2026-06-17T15:06:01.004Z",
  "data": {
    "anomaly_kind": "sandbox_violation",   // rate_spike|sandbox_violation|loop|…
    "severity": "moderate",
    "actor": { "subject": "guest:cursor-1", "role": "guest",
               "agent_kind": "cursor", "session_id": "sess-amber-42" },
    "signals": [
      "payments.py: Dependencia no autorizada: requests (top-level 'requests')",
      "payments.py: Llamada peligrosa: eval()"
    ],
    "detail": "Código propuesto bloqueado por el sandbox de AST."
  }
}
```

## Verificación de la firma (receptor)

```python
import hashlib, hmac, time

def verify(secret: str, headers: dict, raw_body: bytes) -> bool:
    ts = int(headers["X-VibeSync-Timestamp"])
    if abs(time.time() - ts) > 300:           # anti-replay: 5 min
        return False
    mac = hmac.new(secret.encode(), digestmod=hashlib.sha256)
    mac.update(str(ts).encode()); mac.update(b"."); mac.update(raw_body)
    expected = "sha256=" + mac.hexdigest()
    return hmac.compare_digest(expected, headers["X-VibeSync-Signature"])
```

## Consumir en n8n

1. **Webhook node** con el método `POST` → copia la URL a
   `VIBESYNC_WEBHOOK_TARGETS`.
2. **(Recomendado) Code/Crypto node** que recompute el HMAC sobre el cuerpo
   crudo y lo compare con `X-VibeSync-Signature` antes de seguir.
3. **Switch node** sobre `{{$json["event"]}}` para ramificar:
   `collision.detected` → alerta a Slack; `sandbox.rejected` → abre incidente;
   `collision.resolved` con `human_intervention_required=true` → asigna a un
   humano.
4. Los campos de `data` (severidad, rutas, modelo, actor) alimentan
   directamente los nodos siguientes sin llamadas extra.
