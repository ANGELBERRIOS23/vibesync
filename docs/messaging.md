# Notificaciones y comandos por chat (Telegram / WhatsApp)

El agente central avisa por chat ante cada evento notable (colisiones, anomalías,
hallazgos de seguridad, fusiones fallidas, push) — como hace openclaw. Y si eres
**admin**, además puedes **comandarlo** por el mismo chat.

## Roles (lo decide el Host)

| Rol | Recibe avisos | Puede comandar al agente |
|-----|:---:|:---:|
| `admin`   | ✅ | ✅ |
| `watcher` | ✅ | ❌ |

El Host registra a quién avisar; solo los `admin` pueden pedirle cosas al agente.
Los `watcher` (el resto del equipo) **solo reciben**.

## Telegram (oficial, recomendado)

1. Crea un bot con [@BotFather](https://t.me/BotFather) → copia el **token**.
2. Configura el backend:
   ```bash
   VIBESYNC_TELEGRAM_BOT_TOKEN=123456:ABC...
   VIBESYNC_TELEGRAM_WEBHOOK_SECRET=$(python -c "import secrets;print(secrets.token_urlsafe(24))")
   ```
3. Apunta el webhook de Telegram a tu VibeSync (con el **secret token**, que verificamos en cada llamada):
   ```bash
   curl "https://api.telegram.org/bot$TOKEN/setWebhook" \
     -d "url=https://tu-vibesync/integrations/telegram/webhook" \
     -d "secret_token=$VIBESYNC_TELEGRAM_WEBHOOK_SECRET"
   ```
4. Averigua tu `chat_id` (escríbele al bot y mira `getUpdates`, o usa @userinfobot) y regístralo como admin:
   ```bash
   vibesync recipient-add telegram <chat_id> --role admin --label "yo"
   ```

Ahora escríbele al bot: `/status`, `/projects`, `/pending`, `/reviews`, `/help`.

> Para avisar a un grupo, agrega el bot al grupo y registra el `chat_id` del grupo
> (negativo) como `watcher`.

## WhatsApp Cloud API (oficial)

1. En Meta (WhatsApp Business / Cloud API) obtén el **token** y el **phone number id**:
   ```bash
   VIBESYNC_WHATSAPP_TOKEN=EAAG...
   VIBESYNC_WHATSAPP_PHONE_ID=1234567890
   VIBESYNC_WHATSAPP_VERIFY_TOKEN=algo-secreto      # para el handshake GET de Meta
   ```
2. En la consola de Meta, configura el webhook a `https://tu-vibesync/integrations/whatsapp/webhook`
   y usa el mismo `verify_token`. VibeSync responde el *challenge* automáticamente.
3. Registra teléfonos (formato E.164, sin `+`):
   ```bash
   vibesync recipient-add whatsapp 50212345678 --role admin
   ```

## WhatsApp **no oficial** (openwa u otros puentes) — bajo tu propio riesgo

Los puentes no oficiales pueden **violar el ToS de WhatsApp** y banear tu número.
No dependemos de ninguno: si decides usarlos, corre tu puente y regístralo como un
destinatario `webhook` genérico (le hacemos `POST {"text": ...}`):

```bash
vibesync recipient-add webhook https://mi-puente-openwa.local/send --role watcher
```

Tu puente decide a quién entrega. Así openwa puede actualizarse/cambiar sin tocar
VibeSync. (Recomendado: prefiere Telegram o WhatsApp Cloud, que son oficiales.)

## Umbral de ruido

Solo se notifica desde cierta severidad (`none|trivial|simple|moderate|severe`):

```bash
VIBESYNC_NOTIFY_MIN_SEVERITY=moderate   # default: colisiones/anomalías/seguridad sí; commits/push informativos no
```

## Seguridad (cómo lo blindamos)

- **Gestión host-only:** alta/baja de destinatarios exige rol `host` (tu token de dueño).
- **Telegram entrante verificado:** comparamos el `X-Telegram-Bot-Api-Secret-Token`
  en tiempo constante; sin secreto configurado, el webhook **no acepta comandos**.
- **Comandos solo de admins:** un mensaje entrante solo ejecuta si su `chat_id`/teléfono
  está registrado como `admin`. Cualquier otro se ignora en silencio (no filtra info).
- **Solo lectura:** por diseño no exponemos operaciones destructivas por chat.
- **Sin fugas:** los tokens viven en el proceso; nunca se serializan ni se loguean.

## Desde MCP (el agente central)

Con `VIBESYNC_AS_HOST=true`, el agente central usa estas tools MCP:
`vibesync_notify`, `vibesync_recipients`, `vibesync_recipient_add`.

## Endpoints

| Método | Ruta | Auth |
|---|---|---|
| `POST` | `/integrations/recipients` | host |
| `GET`  | `/integrations/recipients` | host |
| `DELETE` | `/integrations/recipients/{id}` | host |
| `POST` | `/integrations/notify` | host |
| `POST` | `/integrations/telegram/webhook` | secret token |
| `GET/POST` | `/integrations/whatsapp/webhook` | verify token + admin |
