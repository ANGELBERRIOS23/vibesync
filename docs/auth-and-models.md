# Modelos y autenticación (y la pregunta de la suscripción)

VibeSync **no depende de IA**. El núcleo (detección de colisiones + fusión 3-way)
es determinista, como git. La IA es un **refuerzo opcional** para conflictos
difíciles. Tienes varias formas de alimentarla — y una que conviene **evitar**.

## Opciones para la IA (de más a menos recomendada para "sin gastar")

| Opción | API key | Costo | Cómo |
|--------|---------|-------|------|
| **Apagar la IA** | no | $0 | `VIBESYNC_AI_ENABLED=false` → núcleo 100% determinista |
| **Modelo local** | no | $0 | `VIBESYNC_LOCAL_BASE_URL=http://localhost:11434/v1` (Ollama, LM Studio, LocalAI, OpenCode-local). El router lo prefiere por costo 0 |
| **API key** | sí | según uso | `VIBESYNC_ANTHROPIC_API_KEY` / `DEEPSEEK` / `MINIMAX`. El router elige por costo/latencia/severidad |
| **Delegar a tu agente local ya logueado** | n/a | tu plan | Conecta Claude Code / OpenCode (con su login oficial) por MCP; ellos llaman al modelo, VibeSync orquesta |

> Con la **fusión 3-way determinista**, la IA solo se necesita para conflictos
> realmente solapados, así que un modelo local pequeño suele bastar.

## Proveedores soportados (poner la key = activar)

Un conector OpenAI-compatible cubre a casi todos: **Kimi/Moonshot, DeepSeek, GLM,
Gemini, OpenRouter, NVIDIA/Nemotron, Groq, OpenAI**, modelos **locales** y Claude
(SDK oficial). Matriz con variables y defaults en el [README](../README.md#-modelos-y-proveedores-pon-la-key-y-listo);
las URLs base y costos de enrutado viven en `src/vibesync/routing/presets.py`.

### El slot "custom" (`allow_risky_auth`) — *on your own risk*

Para cosas fuera de catálogo (Xiaomi **MiMo**, **Trae**, **Devin**, o tu propio
*bridge*) hay un slot genérico que apunta a cualquier endpoint OpenAI-compat:

```bash
VIBESYNC_CUSTOM_BASE_URL=http://localhost:9000/v1
VIBESYNC_CUSTOM_MODEL=mi-modelo
VIBESYNC_CUSTOM_API_KEY=...
VIBESYNC_ALLOW_RISKY_AUTH=true     # reconocimiento explícito del riesgo
```

Está **apagado** salvo que pongas `allow_risky_auth=true`, y al arrancar verás un
**aviso visible**. ¿Por qué "riesgo"? Porque ese slot es también la vía por la que
alguien podría conectar un *bridge* que reusa credenciales de una **suscripción**
— y eso (ver abajo) suele violar el ToS. VibeSync no trae ese bridge; solo te deja
el enchufe genérico y te avisa.

## Sobre usar una **suscripción** (Claude Pro / ChatGPT-Codex / etc.) como "API"

Preguntaste si se puede usar una suscripción como hace PaperClip. Te respondo de
frente:

- **No es la vía recomendable y NO lo implementé.** Reutilizar las credenciales o
  tokens de una **suscripción de consumidor** dentro de un producto de terceros
  para hacer llamadas tipo-API **suele violar los Términos de Servicio** del
  proveedor (Anthropic, OpenAI, etc.), y puede llevar a la **suspensión de la
  cuenta**. No es "ilegal" en sentido penal, pero sí es un incumplimiento de
  contrato y un riesgo real para tu cuenta. Por eso no construyo un mecanismo que
  reuse/imite ese login ni que rodee la facturación de la API.

- **La forma correcta de "usar tu suscripción" es delegar al cliente oficial.**
  Si ya tienes Claude Code u OpenCode logueado con tu plan en tu máquina, esos
  programas usan tu suscripción **dentro de su propio ToS**. VibeSync se conecta a
  ellos por **MCP** y orquesta su trabajo — la suscripción la usa el cliente
  oficial, no VibeSync. Así obtienes "sin API key separada" sin romper reglas.

- **Si lo que quieres es no pagar:** usa un **modelo local** (gratis, arriba) o
  **apaga la IA**. El núcleo sigue funcionando igual.

En resumen: orquestar muchos agentes ✅ (es justo lo que hace VibeSync);
suscripción-como-API ❌ (riesgo de ToS) → usa local, API key, o delega al agente
oficial ya autenticado.
