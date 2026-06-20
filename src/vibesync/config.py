"""Configuración central de VibeSync (pydantic-settings).

Powered by VibeSync — creado originalmente por Angel Berrios.
https://github.com/ANGELBERRIOS23/vibesync
(Aviso de atribución exigido por la AGPLv3 §7(b); no eliminar.)
"""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Ajustes leídos del entorno con prefijo ``VIBESYNC_`` o de un ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="VIBESYNC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── App ────────────────────────────────────────────────────────────────
    app_name: str = "VibeSync"
    environment: Literal["dev", "staging", "prod"] = "dev"
    host: str = "0.0.0.0"
    port: int = 8000
    public_url: str = "http://localhost:8000"
    # Abre un túnel Cloudflare al arrancar el host (URL pública https automática).
    tunnel: bool = False
    # Orígenes CORS permitidos (para dashboards/IDEs web). CSV o lista.
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["*"])

    # ── Seguridad / JWT (Zero-Trust) ─────────────────────────────────────────
    jwt_secret: str = "change-me-in-prod"
    jwt_algorithm: str = "HS256"
    host_token_ttl_seconds: int = 3600
    guest_token_ttl_seconds: int = 900
    host_bootstrap_token: str = "change-me-bootstrap"

    # ── Router dinámico de LLMs ──────────────────────────────────────────────
    # Si es False, el núcleo opera 100% determinista (fusión 3-way tipo git, sin
    # llamadas a LLM). True ⇒ la IA refuerza los conflictos difíciles.
    ai_enabled: bool = True
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-4-8"
    deepseek_api_key: str | None = None
    deepseek_model: str = "deepseek-chat"
    minimax_api_key: str | None = None
    minimax_model: str = "MiniMax-Text-01"
    # Carril LOCAL sin API key (Ollama/LM Studio/LocalAI/OpenCode-local). Si se
    # define `local_base_url`, el router lo usa GRATIS (costo 0) y prioritario.
    local_base_url: str | None = None
    local_model: str = "llama3.1"
    local_api_key: str | None = None
    local_tier: int = 2
    # Proveedores extra OpenAI-compatibles (pon la key para activarlos; el modelo
    # cae al default del preset si lo dejas vacío — ver routing/presets.py).
    openai_api_key: str | None = None
    openai_model: str = ""
    gemini_api_key: str | None = None
    gemini_model: str = ""
    kimi_api_key: str | None = None
    kimi_model: str = ""
    glm_api_key: str | None = None
    glm_model: str = ""
    openrouter_api_key: str | None = None
    openrouter_model: str = ""
    nvidia_api_key: str | None = None
    nvidia_model: str = ""
    groq_api_key: str | None = None
    groq_model: str = ""
    # Slot 100% custom (Xiaomi MiMo, Trae, Devin, tu propio bridge…). Requiere
    # `allow_risky_auth=true` como reconocimiento explícito (ver docs/auth-and-models.md).
    custom_base_url: str | None = None
    custom_model: str = "default"
    custom_api_key: str | None = None
    custom_name: str = "custom"
    custom_tier: int = 2
    allow_risky_auth: bool = False
    routing_cost_ceiling_usd: float = 0.05
    routing_latency_budget_ms: int = 4000

    # ── Mensajería / notificaciones (Telegram, WhatsApp, webhook) ─────────────
    # El agente central avisa por estos canales y, para los admins, recibe
    # comandos. El Host registra destinatarios vía POST /integrations/recipients.
    telegram_bot_token: str | None = None
    # Token secreto que Telegram reenvía en CADA webhook entrante; lo verificamos
    # (cabecera X-Telegram-Bot-Api-Secret-Token) para asegurar que viene de
    # Telegram. Imprescindible en prod si usas el webhook entrante.
    telegram_webhook_secret: str = ""
    whatsapp_token: str | None = None
    whatsapp_phone_id: str | None = None
    whatsapp_api_version: str = "v21.0"
    # Token de verificación del handshake GET del webhook de WhatsApp Cloud (Meta).
    whatsapp_verify_token: str = ""
    # Umbral mínimo para notificar: none|trivial|simple|moderate|severe.
    notify_min_severity: str = "moderate"

    # ── Webhooks / eventos ───────────────────────────────────────────────────
    webhook_signing_secret: str = "change-me-webhook"
    webhook_timeout_seconds: float = 5.0
    webhook_max_retries: int = 3
    webhook_targets: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # ── Git agnóstico (Trunk-Based) ──────────────────────────────────────────
    git_provider: Literal["github", "gitlab", "gitea"] = "github"
    git_token: str | None = None
    git_repo: str | None = None
    git_trunk: str = "main"
    gitea_base_url: str | None = None

    # ── Sandbox de AST ───────────────────────────────────────────────────────
    allowed_dependencies: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["fastapi", "pydantic", "httpx", "anthropic", "uvicorn"]
    )

    # ── Auditoría ────────────────────────────────────────────────────────────
    # Ruta del JSONL de auditoría (debe ser escribible por el proceso).
    audit_path: str = "audit/vibesync-audit.jsonl"

    # ── Guardrails (Zero-Trust para agentes) ─────────────────────────────────
    # Globs que exigen aprobación humana antes de consolidar (CSV o lista).
    protected_paths: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Tope de gasto USD por proyecto (None = sin tope).
    project_budget_usd: float | None = None
    # Freno anti-loop: máximo de intents por minuto y por (proyecto, agente).
    intent_rate_limit_per_min: int = 120
    # Memoria de equipo (JSONL).
    memory_path: str = "data/team-memory.jsonl"

    # ── Persistencia del estado (sobrevive reinicios/redeploys) ───────────────
    # Snapshots JSON de proyectos/invites/recipients/tareas/aprobaciones/reviews
    # y versión del árbol. Vacío ("") = todo en memoria (efímero). En VPS, DÉJALO
    # y monta `state_dir` (y `data/`) en un volumen para no perder estado.
    state_dir: str = "data/state"
    persist_interval_seconds: int = 10

    # ── Verificación (tests en el loop) ──────────────────────────────────────
    # Comando que valida el resultado fusionado antes de consolidar. None → usa
    # `py_compile` (solo parsea, seguro). Ej.: "pytest -q". OJO: una suite real
    # EJECUTA código de agentes → en prod corre esto en un sandbox aislado.
    verify_command: str | None = None

    # ── Multi-réplica (CRDT) ─────────────────────────────────────────────────
    # Identidad de esta réplica para el desempate determinista del CRDT.
    replica_id: str = ""

    @field_validator("webhook_targets", "allowed_dependencies", "cors_origins",
                     "protected_paths", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Permite definir listas como CSV en el entorno (``a,b,c``)."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"

    @property
    def is_exposed(self) -> bool:
        """¿El host es alcanzable fuera de esta máquina (túnel/dominio público)?"""
        url = self.public_url
        return self.tunnel or not url.startswith(("http://localhost", "http://127.0.0.1"))

    def effective_cors_origins(self) -> list[str]:
        """CORS efectivo: ``*`` cómodo en local; restringido al exponerse."""
        if self.cors_origins != ["*"]:
            return self.cors_origins
        return [self.public_url] if self.is_exposed else ["*"]

    def assert_production_ready(self) -> None:
        """Fail-fast: se niega a arrancar en producción con secretos por defecto."""
        if not self.is_prod:
            return
        insecure = {"change-me-in-prod", "change-me-bootstrap", "change-me-webhook"}
        bad: list[str] = []
        if self.jwt_secret in insecure or len(self.jwt_secret) < 32:
            bad.append("VIBESYNC_JWT_SECRET (mín. 32 chars)")
        if self.host_bootstrap_token in insecure:
            bad.append("VIBESYNC_HOST_BOOTSTRAP_TOKEN")
        if self.webhook_signing_secret in insecure:
            bad.append("VIBESYNC_WEBHOOK_SIGNING_SECRET")
        # Si el webhook entrante de Telegram está activo, su secreto es obligatorio
        # en prod (sin él, cualquiera podría inyectar "comandos de admin").
        if self.telegram_bot_token and len(self.telegram_webhook_secret) < 16:
            bad.append("VIBESYNC_TELEGRAM_WEBHOOK_SECRET (mín. 16 chars)")
        if bad:
            raise RuntimeError(
                "Configuración insegura para producción; define: " + ", ".join(bad)
            )

    def runtime_warnings(self) -> list[str]:
        """Avisos no fatales que conviene mostrar al arrancar (seguridad/ToS)."""
        warns: list[str] = []
        if self.is_exposed and not self.is_prod:
            warns.append(
                "Host EXPUESTO a internet en modo 'dev'. Una quick-tunnel no tiene "
                "login: cualquiera con la URL llega. Ciérralo al terminar; para algo "
                "permanente usa Cloudflare Access o un VPS (ver docs/security.md)."
            )
        if self.allow_risky_auth:
            warns.append(
                "VIBESYNC_ALLOW_RISKY_AUTH=true — el slot 'custom' está habilitado "
                "BAJO TU PROPIO RIESGO. Reutilizar credenciales de una suscripción "
                "de consumidor para llamadas tipo-API suele violar el ToS del "
                "proveedor y puede suspender tu cuenta. Ver docs/auth-and-models.md."
            )
        if self.telegram_bot_token and not self.telegram_webhook_secret:
            warns.append(
                "Telegram activo SIN VIBESYNC_TELEGRAM_WEBHOOK_SECRET — el webhook "
                "entrante quedará deshabilitado por seguridad (no se aceptarán "
                "comandos de admin) hasta que definas un secreto."
            )
        return warns


@lru_cache
def get_settings() -> Settings:
    """Singleton cacheado de los ajustes (inyectable en FastAPI)."""
    return Settings()
