# Desplegar VibeSync en Easypanel

VibeSync trae `Dockerfile`, `.dockerignore` y `docker-compose.yml`, así que
Easypanel lo despliega sin cambios. Easypanel usa Traefik como reverse proxy
(termina TLS y **soporta WebSockets de forma nativa**), por lo que `wss://` al
endpoint `/ws/agents` funciona sin configuración extra.

## Antes de empezar (1 vez)

- [ ] **Completa el `LICENSE`** con el texto íntegro de la AGPLv3 si vas a
      publicarlo: `make license` y pega la sección `TERMS AND CONDITIONS`
      conservando los Términos Adicionales §7. (El despliegue funciona sin esto,
      pero la cesión de licencia no es válida hasta completarlo.)
- [ ] Sube el repo a GitHub/GitLab/Gitea (Easypanel despliega desde Git) o usa
      su despliegue por imagen.
- [ ] Genera los secretos:
      ```bash
      python -c "import secrets; print('JWT_SECRET =', secrets.token_urlsafe(48))"
      python -c "import secrets; print('BOOTSTRAP  =', secrets.token_urlsafe(32))"
      python -c "import secrets; print('WEBHOOK    =', secrets.token_urlsafe(32))"
      ```

## Pasos en Easypanel

1. **Project → Create Service → App.**
2. **Source:** conecta el repositorio Git y la rama (`main`).
3. **Build:** selecciona **Dockerfile** (Easypanel detecta el `Dockerfile` de la
   raíz automáticamente). No necesitas Nixpacks.
4. **Deploy / Proxy:** expón el **puerto del contenedor `8000`** y asígnale un
   dominio. Traefik enrutará HTTP y WebSocket al mismo puerto.
5. **Environment:** añade las variables (Easypanel las inyecta al entorno del
   contenedor; `pydantic-settings` las lee directamente — **no hace falta un
   `.env` dentro de la imagen**):

   ```env
   VIBESYNC_ENVIRONMENT=prod
   VIBESYNC_PUBLIC_URL=https://tu-dominio
   VIBESYNC_JWT_SECRET=<48+ chars>
   VIBESYNC_HOST_BOOTSTRAP_TOKEN=<token fuerte>
   VIBESYNC_WEBHOOK_SIGNING_SECRET=<token fuerte>
   VIBESYNC_AUDIT_PATH=/app/audit/vibesync-audit.jsonl
   # Persistencia del estado (proyectos, invites, tareas, aprobaciones, historial)
   VIBESYNC_STATE_DIR=/app/data/state
   VIBESYNC_MEMORY_PATH=/app/data/team-memory.jsonl
   # LLMs (opcional — sin ellas el router simula y escala a humano)
   VIBESYNC_ANTHROPIC_API_KEY=...
   VIBESYNC_DEEPSEEK_API_KEY=...
   VIBESYNC_MINIMAX_API_KEY=...
   # Webhooks (opcional) — p. ej. tu n8n
   VIBESYNC_WEBHOOK_TARGETS=https://n8n.tu-dominio/webhook/vibesync-collisions
   # Git agnóstico (opcional)
   VIBESYNC_GIT_PROVIDER=github
   VIBESYNC_GIT_TOKEN=...
   VIBESYNC_GIT_REPO=owner/repo
   ```

6. **Volumes (¡importante!):** monta **dos** volúmenes persistentes:
   - **`/app/data`** — estado + historial + memoria (proyectos, invites, tareas,
     aprobaciones, reviews). **Sin este volumen, cada redeploy BORRA todo ese
     estado** (incluidos los links de invitación activos).
   - **`/app/audit`** — el JSONL de auditoría.
   El contenedor corre como usuario sin privilegios; ambos paths ya quedan
   escribibles.
7. **Health check:** ruta `/health`, puerto `8000` (la imagen también trae un
   `HEALTHCHECK` propio).
8. **Deploy.**

## Verificación post-deploy

```bash
curl https://tu-dominio/health      # {"status":"ok", ...}
curl https://tu-dominio/source      # oferta de código fuente (AGPLv3 §13)

# Bootstrap del Host y emisión de invitado
curl -s https://tu-dominio/auth/host -H 'content-type: application/json' \
  -d '{"subject":"host:1","session_id":"s1","bootstrap_token":"<BOOTSTRAP>"}'
```

El agente local se conecta luego a `wss://tu-dominio/ws/agents?token=<GUEST_JWT>`.

## Alternativa: Compose

Easypanel también acepta el `docker-compose.yml` incluido (Service → Compose).
Define el `env_file`/variables y el volumen `./audit:/app/audit` desde la UI.

## Notas de producción

- **Escalado horizontal:** el `StateTree` y el gestor de conexiones WebSocket
  son **en memoria**. Para correr múltiples réplicas detrás de Easypanel,
  respalda `core/state_tree.py` con Redis/Postgres y usa un bus (Redis Pub/Sub)
  para el broadcast entre instancias. Una sola réplica funciona tal cual.
- **Sin claves de LLM**, las colisiones que requieren modelo se **escalan** a
  intervención humana — comportamiento seguro por defecto.
- Rota `VIBESYNC_*_SECRET`/tokens periódicamente desde el panel de Environment.
