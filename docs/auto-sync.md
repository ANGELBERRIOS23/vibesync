# Sincronización en tiempo real (auto-pull)

Objetivo: **sin que el dev toque nada, su copia local se actualiza a lo que hay
en Git/GitHub, en tiempo real.** Y al revés: lo que se consolida en la nube se
empuja a Git y se propaga a todos los IDEs del proyecto.

## El ciclo

```
GitHub/GitLab/Gitea ──push──▶ POST /webhooks/git ──▶ VibeSync
        ▲                                               │ 1) git pull del ESPEJO
        │                                               │ 2) versión++ del proyecto
        │                                               │ 3) broadcast WS a los IDEs
        │                                               ▼
        └────── push consolidado ◀── commit ◀──  cada IDE recibe `git_update`
                                                   └▶ sync-client hace git pull SOLO
```

## Piezas (todo ya en el repo)

| Pieza | Archivo | Rol |
|-------|---------|-----|
| **Proyecto + registro** | [`projects/`](../src/vibesync/projects) | Multi-proyecto: cada uno = su repo + su espejo + su versión. |
| **Espejo del servidor** | [`git/mirror.py`](../src/vibesync/git/mirror.py) | Clon que mantiene la nube ("tiene todo el código"); hace `pull --ff-only`. |
| **Webhook entrante** | [`api/routes/webhooks.py`](../src/vibesync/api/routes/webhooks.py) | `POST /webhooks/git` (firmado HMAC) → actualiza espejo y difunde. |
| **Broadcast por proyecto** | [`sync/connection_manager.py`](../src/vibesync/sync/connection_manager.py) | Envía `git_update` a todos los IDEs del proyecto. |
| **Sync-client del IDE** | [`sync_client.py`](../src/vibesync/sync_client.py) | Escucha y hace el **auto-pull seguro** en la copia local. |
| **Admin de proyectos** | [`api/routes/projects.py`](../src/vibesync/api/routes/projects.py) | `POST /projects` (Host) registra y clona el espejo. |

## Regla de seguridad (nunca rompe tu local)

Antes de tocar nada, el sync-client calcula un **veredicto** (`mirror.update_verdict`)
y solo actualiza si es demostrablemente seguro:

| Veredicto | Qué pasa |
|-----------|----------|
| `up_to_date` | nada que hacer |
| `fast_forward` | copia limpia → `git pull --ff-only` (`✓ AUTO-ACTUALIZADO`) |
| `dirty_safe` | editas OTROS archivos (no los que cambiaron) → pull seguro (git no los toca) |
| `conflict_risk` | **editas un archivo que también cambió arriba** → **NO toca nada**, escala |
| `diverged` | tienes commits locales sin publicar (no es fast-forward) → **NO toca nada**, escala |

Cuando escala, el daemon **reporta la pendiente** (`POST /sync/report`) en vez de
arriesgar tu trabajo. Tu edición local queda intacta.

## Token-friendly: automatización, no "agente siempre encendido"

El sync-client es **automatización pura: no llama a ningún LLM** y no gasta
tokens en cada cambio de git. El agente solo se involucra **bajo demanda**:
cuando quiere, llama al tool MCP `vibesync_pending_sync` (→ `GET /sync/pending`)
para ver si hay algo sostenido y decidir cómo proceder (p. ej. "confirma tus
cambios y luego actualizo"). Así el modelo —y los tokens— entran solo cuando hay
una decisión real que tomar.

## Endurecimiento de producción (ya aplicado)

- Webhook responde 202 al instante y hace el `git pull` + broadcast en
  **background**, con **lock por proyecto** (pushes simultáneos no corrompen el
  espejo) y firmas GitHub/GitLab/Gitea.
- Todos los comandos `git` tienen **timeout**; repos privados usan token vía
  `http.extraHeader` (no se persiste en la config).
- El daemon **reconecta con backoff** y refresca el token si se cae la conexión.
- El servidor hace **fail-fast** si arranca en `prod` con secretos por defecto.

## Verlo funcionar (sin red, sin GitHub)

```bash
bash scripts/demo_autopull.sh
```

Monta un "GitHub" local (repo bare) + una copia de IDE, arranca VibeSync y el
sync-client, simula un push de un compañero, dispara el webhook y muestra cómo
`feature.py` aparece **solo** en la copia del IDE.

## Conectarlo a GitHub de verdad

1. Despliega VibeSync (Easypanel) con `VIBESYNC_WEBHOOK_SIGNING_SECRET`.
2. Registra el proyecto: `POST /projects` con `remote` = tu repo y un
   `mirror_path` escribible.
3. En GitHub → repo → Settings → Webhooks: URL `https://tu-dominio/webhooks/git`,
   content-type `application/json`, secret = el mismo `WEBHOOK_SIGNING_SECRET`,
   evento `push`. (GitHub firma como `X-Hub-Signature-256`, que el endpoint ya
   acepta.)
4. Cada IDE corre el sync-client (o, a futuro, el conector MCP lo embebe) con
   `VIBESYNC_PROJECT_ID` y la ruta local del repo.

Listo: cualquier push —hecho por VibeSync o por fuera— se propaga a todos los
IDEs del proyecto en tiempo real.
