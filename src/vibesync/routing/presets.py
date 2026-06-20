"""Presets de proveedores OpenAI-compatibles.

Activar uno = poner su API key (p. ej. ``VIBESYNC_KIMI_API_KEY``). El modelo es
configurable (``VIBESYNC_KIMI_MODEL``); los defaults son un punto de partida —
verifica/ajusta el id exacto que ofrezca tu proveedor. Los costos son
estimaciones SOLO para el enrutado (no facturación) y puedes afinarlos.
"""
from __future__ import annotations

# name → base_url, tier, costo USD/1k (in/out), latencia estimada, modelo default
PRESETS: dict[str, dict] = {
    "openai":     {"base": "https://api.openai.com/v1", "tier": 3,
                   "in": 0.0005, "out": 0.0015, "lat": 2500, "model": "gpt-4o-mini"},
    "gemini":     {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "tier": 3,
                   "in": 0.0003, "out": 0.0010, "lat": 2000, "model": "gemini-1.5-flash"},
    "kimi":       {"base": "https://api.moonshot.cn/v1", "tier": 2,  # Moonshot / Kimi
                   "in": 0.0003, "out": 0.0012, "lat": 1800, "model": "moonshot-v1-8k"},
    "glm":        {"base": "https://open.bigmodel.cn/api/paas/v4", "tier": 2,  # Zhipu GLM
                   "in": 0.0002, "out": 0.0008, "lat": 1800, "model": "glm-4-flash"},
    "openrouter": {"base": "https://openrouter.ai/api/v1", "tier": 3,  # agregador (muchos modelos)
                   "in": 0.0005, "out": 0.0015, "lat": 2500, "model": "openai/gpt-4o-mini"},
    "nvidia":     {"base": "https://integrate.api.nvidia.com/v1", "tier": 2,  # NIM / Nemotron
                   "in": 0.0002, "out": 0.0008, "lat": 2000,
                   "model": "nvidia/llama-3.1-nemotron-70b-instruct"},
    "groq":       {"base": "https://api.groq.com/openai/v1", "tier": 2,  # ultra rápido
                   "in": 0.0001, "out": 0.0003, "lat": 600, "model": "llama-3.3-70b-versatile"},
}
