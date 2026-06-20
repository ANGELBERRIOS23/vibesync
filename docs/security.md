# Seguridad y exposición a la red

VibeSync es Zero-Trust por dentro (JWT efímeros, sandbox de AST, aprobaciones
humanas, auditoría). Pero **exponer el host a internet** cambia el modelo de
amenaza. Esta guía es honesta sobre el riesgo y cómo bajarlo.

## ¿Es seguro exponerlo con un túnel rápido?

Una **quick tunnel** de Cloudflare (`*.trycloudflare.com`, lo que abre
`vibesync-host --tunnel`) te da una URL pública https sin abrir puertos. Pero:

- **No tiene autenticación propia.** Cualquiera con la URL llega al host. La URL
  es difícil de adivinar, pero si se filtra (la reenvían, queda en un historial),
  queda expuesta.
- Es **efímera**: la URL muere al cerrar el túnel y cambia al reabrir.

**Veredicto:** correcto para una **prueba corta y supervisada** con un colaborador
de confianza. **No** para dejar algo prendido en producción.

### Qué queda expuesto (y qué no)

| Expuesto con la URL | Protegido |
|---|---|
| `/health`, `/dashboard` (HTML), `/docs`, `/source` (código de VibeSync, exigido por AGPL) | El código de **tu** proyecto: solo se baja con un **código de invitación** válido |
| `/join/{code}` si tienen el código | `/auth/host`: exige el **bootstrap token** (llave maestra, solo local) |
| Proponer cambios como invitado (con código) | Push a tu Git: con `push_mode=host` **no** se hace push; lo sensible exige **aprobación** |

Peor caso realista de una prueba: alguien con el link descarga el snapshot del
proyecto. Por eso: **manda el link solo a quien invitas y cierra el host al terminar.**

## Cómo lo endurece VibeSync

- **`push_mode=host`** en pruebas: el central coordina, **no** escribe en tu GitHub.
- **Aprobaciones (HITL):** rutas protegidas o secretos detectados → el commit se
  **retiene** hasta tu visto bueno (botones en el chat).
- **Detección de secretos** antes de consolidar (claves/API keys/tokens).
- **Freno anti-loop** y **auditoría** de cada acción.
- **CORS se restringe solo** al exponerse: si dejas `CORS_ORIGINS=*`, en local es
  `*` (cómodo) pero con túnel/dominio se limita al propio origen.
- **Aviso de arranque** cuando el host queda expuesto en modo `dev`.
- El **bootstrap token** nunca viaja por el túnel; vive solo en tu máquina.

## Producción de verdad (en vez del túnel rápido)

1. **Cloudflare Tunnel con nombre + Cloudflare Access** — pones **login** (Google,
   correo, etc.) *delante* del host. Nadie entra sin autenticarse, aunque tenga la
   URL. Es la forma correcta de exponer permanentemente.
2. **VPS / Easypanel** — el cerebro vive en la nube (no tu laptop), `environment=prod`
   (fail-fast con secretos por defecto), `push_mode=cloud` + token de GitHub, dominio
   estable y TLS. Ver [`deploy-easypanel.md`](deploy-easypanel.md).

## Checklist antes de exponer

- [ ] Secretos fuertes (`JWT_SECRET` ≥32, bootstrap y webhook rotados).
- [ ] `push_mode=host` (o `cloud` con un token de Git de permisos mínimos).
- [ ] Rutas sensibles en `VIBESYNC_PROTECTED_PATHS` (exigen aprobación).
- [ ] Mandar el link solo a quien invitas; **cerrar el host al terminar**.
- [ ] Para algo permanente: Cloudflare Access o VPS con `environment=prod`.
